# Codex Cloud e simulação da VPS

O agente gerenciado, o login do Cloud e o acesso ao GitHub ficam na sessão.
O [Compose de testes](compose.test.yaml) executa a imagem de
[distribuição](../distribution/README.md) em Ubuntu 24.04, com a conta
`dev`, os hooks restritos e os MCPs. A validação funciona sem login no
Codex interno. O checkout do toolkit é montado somente para leitura. O
serviço não tem rede, socket do motor ou acesso ao HOME do host.

## Inicialização e manutenção do Cloud

Use uma revisão que contenha estes arquivos e mantenha o checkout `agent-code-toolkit` em `/workspace`. O ambiente do Cloud fornece Git, curl 7.84+,
Docker rootless com BuildKit, Compose v2 e os certificados da sessão.
O primeiro build baixa os artefatos e a base Trivy. Reserve espaço para a
imagem, o cache do build e o sistema de arquivos do serviço.

Use este comando no script de inicialização do ambiente.

```sh
sh /workspace/agent-code-toolkit/lab/setup-codex-cloud.sh
```

Use este comando no script de manutenção após restaurar o ambiente.

```sh
sh /workspace/agent-code-toolkit/lab/maintain-codex-cloud.sh
```

Os dois conferem origens e revisões locais, recompõem a imagem pelo cache
do motor, atualizam a camada do Trivy por dia UTC e sobem o serviço no
projeto `toolkit-cloud`. O diagnóstico verifica os hooks e os dois servidores
estruturais em execução. A preparação não muda branches nem grava no perfil
gerenciado do Codex. Alterar estes arquivos no Git não publica por si só
uma nova configuração do ambiente Cloud.

| Variável de execução | Repositórios com leitura de conteúdo |
| --- | --- |
| `AGENT_CODE_TOOLKIT_PAT` | `Malnati/agent-code-toolkit` |

Configure o PAT para a leitura do GitHub. Se estiver indisponível durante
a preparação, a etapa local continua e registra um aviso. O script exige `origin` HTTPS de leitura e escrita no formato
`https://github.com/ORG/REPO.git`. Envia o PAT pela entrada padrão do curl
apenas para a leitura de main e retira o token antes do build. Um aviso de
OAuth significa que o acesso do Cloud foi intermediado e a leitura não
comprova os escopos individuais.

Na raiz do toolkit, use os comandos abaixo.

| Comando | Função |
| --- | --- |
| `make cloud-setup` ou `make lab-setup` | Inicialização |
| `make cloud-maintenance` | Reaplicação após restauração |
| `make cloud-check` | Validação estrita de Git e GitHub com o PAT do toolkit |
| `make cloud-test` | Análise Python e TypeScript offline, scanner Python, consultas ast-grep e Serena, ordem dos hooks e recusas MANTIS em projeto descartável |
| `make cloud-exec < lab/diagnostic.json` | Execução de um plano estruturado pelo agente externo |
| `make cloud-down` | Encerramento do projeto de testes |
| `make native-test` | Suíte legada em um host que já tenha o prefixo e a venv nativos |

Os comandos `cloud-test` e `cloud-exec` exercitam o controle externo descrito
abaixo. A simulação valida a instalação e o comportamento do toolkit, sem
reproduzir o kernel da VPS ou emitir um status de publicação do Ubuntu.

## Laboratório opcional em Ubuntu 24.04 com Docker

O serviço `codex` monta o checkout **real**, incluindo seu diretório
`.git`, com leitura e escrita. Uma edição, troca de branch ou commit no
container afeta imediatamente o Cloud. Parar ou recriar o serviço preserva
essas mudanças. Use uma branch de teste e confira `make lab-diff` antes de
trocar de branch. Não execute comandos destrutivos para limpar o laboratório.

## Preparação

Na raiz de `agent-code-toolkit`, use Linux com Docker rootless e BuildKit,
Compose v2.24.4 ou superior, GNU Make, dpkg, jq, curl, Python 3, Node.js 22.18+, Git, tar e
sha256sum. O Compose monta apenas o checkout do toolkit.
O UID 1000 de dentro do container precisa ter acesso aos checkouts e ao Git.
Este Cloud mapeia o UID 1000 para o mesmo UID no host. Confira o mapeamento
antes de usar outra máquina. Não use chmod recursivo ou safe.directory global.

```sh
make lab-test
make lab-up
make lab-integration
make lab-diff
make lab-shell
```

- `lab-docker-setup` é a etapa de preparação do Docker, já chamada
  pelo build. Confere o daemon rootless, valida o Compose e prepara em
  `lab/.tmp` o perfil seccomp e o pacote Codex fixado em
  `manifest/sources.lock`. Os dois downloads têm SHA-256 verificado.
- `lab-test` executa testes unitários e o serviço descartável `probe`, sem
  rede, credenciais ou checkouts. Ele verifica se o diretório externo aceita
  escrita antes do isolamento, depois exige sucesso dentro do workspace e
  recusa de escrita fora dele para bubblewrap e Codex. Um processo que nem
  chegou a executar a prova também falha.
- `lab-default` repete a prova com o seccomp padrão do Docker. Neste Cloud
  espera-se código diferente de zero por bloqueio dos namespaces.
- `lab-up` inicia o container e chama `lab-check` para validar UID,
  privilégios e o repositório do toolkit. `lab-integration` repete a prova no
  serviço e verifica no host uma gravação temporária do Codex em
  `lab/.tmp`. Não há clone, sincronização, token GitHub ou montagem do
  diretório pessoal do host. Para operações remotas autenticadas, use o Git
  do Cloud sobre os mesmos arquivos. O bind mount não transfere a sessão.
- `lab-down` remove o serviço, inclusive seu home temporário e login.
  O cache de build e os arquivos dos checkouts permanecem.

## Instalação do toolkit

A imagem inicial contém apenas Codex e pré-requisitos da prova. Para testar
a instalação completa, revise o plano e use o SHA-256 final dele.

```sh
make lab-plan
make lab-install APPROVE_DEPS=SHA256_DO_PLANO
make lab-up LAB_IMAGE=installed
make lab-doctor
make lab-integration
```

Substitua o marcador antes de executar. Use `LAB_IMAGE=installed` nas próximas
chamadas a `lab-up` para conservar essa imagem. A etapa administrativa ocorre
somente no build rootless. O instalador oficial usa o deployment `codex-vps`,
usuário `dev` e raiz `/srv/workspaces`. A instalação usa o conteúdo local dos
arquivos rastreados do toolkit, incluindo edições não commitadas. Adicione
arquivos novos ao índice para incluí-los. Repita o build para atualizar a
instalação. A montagem mostra imediatamente as edições no código-fonte.

Quando o Cloud informa `https_proxy=http://proxy:8080`, o Make resolve o
endereço no host e inclui a CA pública do ambiente na imagem. A instalação
do laboratório adapta apenas a cópia de build de `codex-vps.sh` e
`mcp_dependencies.py` para fornecer o proxy às etapas com ambiente limpo.
O inventário dessa cópia é regenerado. Essa variante difere do instalador
de produção. Os arquivos do checkout permanecem intactos. Não publique a
imagem do laboratório.

## Controle externo pelo Codex Cloud

Com a imagem instalada em execução, a sessão Cloud interpreta o prompt e
envia um plano JSON pela entrada padrão. O executor usa o usuário `dev`,
os hooks registrados em `/home/dev/.codex` e os MCPs locais por stdio.
Não requer login no Codex interno. Não envie segredos no plano.

```sh
make lab-up LAB_IMAGE=installed
make lab-exec < lab/diagnostic.json
make lab-validate
```

Por exemplo, para localizar retornos e listar símbolos em um arquivo:

```sh
make lab-exec <<'JSON'
{
  "repo": "agent-code-toolkit",
  "steps": [
    {"op": "find", "file": "tests/fixtures/similarity/orders.py", "pattern": "return $EXPR"},
    {"op": "symbols", "file": "tests/fixtures/similarity/orders.py"}
  ]
}
JSON
```

Selecione `agent-code-toolkit` e inclua de 1 a 12 operações.
O executor começa com `toolkit-doctor`. A operação `head` consulta a revisão Git.
`find` usa `ast-grep.find_code` e devolve até 20 linhas de início, contando
a partir de 1. `symbols` usa o LSP do Serena para listar símbolos ou consultar
um identificador pelo campo opcional `name`. O executor aceita arquivos Python
de até 1 MiB e recusa links simbólicos. Cada análise usa uma cópia isolada
chamada `sample.py`. Isso evita gravar configurações no checkout e limita o
contexto ao arquivo. Não há execução de shell, REPL ou patches arbitrários
fornecidos no plano.

Cada operação de shell ou chamada MCP `tools/call` passa por `PreToolUse` e,
se iniciada, por `PostToolUse`. O turno termina com `Stop`, inclusive nas
falhas. A inicialização do transporte e a descoberta de ferramentas são
internas. Confira os eventos JSON em stderr e o resultado final em stdout.
Falhas, respostas inválidas e recusas interrompem a execução com código
diferente de zero. O `Stop` pode apontar alterações preexistentes no checkout.

`lab-validate` verifica a ordem dos eventos e as respostas de buscas positivas
e negativas no [plano de diagnóstico](diagnostic.json). Em um Git descartável,
exige a recusa de uma chamada direta ao ast-grep, a detecção de `BadName.md`
e o bloqueio do encerramento até a correção para `bad-name.md`. As três
recusas esperadas têm `fixture: true`. O teste só passa se a correção for aceita.

O executor chama os hooks do MANTIS por conta própria. Ele não intercepta
outros comandos Docker, não implementa o sandbox do Codex e não atesta o
despacho nativo de eventos pelo CLI interno. Use código de confiança.

## Prompts e configuração

Para conferir uma sessão ChatGPT já ativa no container, execute
`make lab-verify-chatgpt`. O teste exige o usuário dev, remove as variáveis de
autenticação por chave do processo e solicita uma multiplicação aleatória
em modo somente leitura. Só passa quando a resposta do modelo confere.
Não inicia login nem importa credenciais do host. A sessão gerenciada do
Cloud pode indicar login local e ainda receber HTTP 401 na chamada ao modelo.


`make lab-codex` abre o Codex interativo como dev. Para autenticação por
API, disponibilize OPENAI_API_KEY como secret no processo externo e use
`make lab-login` ou `LAB_LOGIN=yes make lab-up`. A chave passa pela entrada
padrão e o Codex mantém o login no home do container. Recriar o serviço
exige novo login. Uma chamada de modelo pode gerar custos.

`LAB_CONFIG=/caminho/config.toml` em `lab-up` substitui integralmente o
config.toml interno. Use apenas um arquivo confiável e preserve os hooks e
MCPs esperados. Omitir a variável não desfaz uma substituição anterior no
mesmo container. `LAB_MODEL` seleciona o modelo ao iniciar o serviço.
`make lab-run` envia o prompt de diagnóstico de `lab/smoke.md` ou o arquivo
indicado por `LAB_PROMPT`. Revise o prompt antes de executar. O workspace
gravável contém o repositório do toolkit.

## Limites da prova

Os dois serviços usam UID/GID 1000, sem capabilities, com no-new-privileges
e sem o socket Docker. O perfil do Moby fixado no Makefile libera também
clone, unshare, mount, umount2 e pivot_root. Isso amplia a superfície de
syscalls e mantém as verificações de permissão do kernel. Use somente
código confiável. O bubblewrap reutiliza /proc do container. Montar uma
nova instância de procfs falhou neste ambiente. A prova avalia escrita
no filesystem. Não certifica isolamento de processos ou de rede.

## Revisão Ubuntu e instalação descartável

Em um checkout revisado, com Docker rootless e a imagem instalada do
laboratório, prepare [as ferramentas de segurança e o banco offline](../docs/python-security.md).
Defina `PYTHON_SECURITY_TOOL_DIR` e `OFFLINE_CACHE_DIR` com caminhos absolutos.
Use uma revisão confiável sem credenciais no ambiente.

```sh
export TOOLKIT_EXPECT_COMMIT="$(git rev-parse HEAD)"
make lab-revision
make lab-vps
```

O primeiro comando de validação envia os objetos Git da revisão ao container,
confere a segurança Python sem rede e executa política, suíte, pacotes,
instalação e testes do controle externo. O segundo usa um arquivo tar do
commit para ensaiar o deployment em Ubuntu descartável. No Codex Cloud,
o ensaio VPS adapta os ambientes limpos na cópia temporária para usar
o proxy de saída e regenera o inventário dessa cópia. Confira a revisão
do PR e a base antes de registrar os resultados. Os comandos não publicam
status nem alteram a VPS real.

## Publicar toolkit/ubuntu

Use o publicador em um **executor confiável e exclusivo**, separado dos
containers que testam a revisão. Antes de fornecer credenciais, revise a
revisão e os comandos que rodam no host, incluindo o Makefile, o laboratório
e os Dockerfiles. Rode uma cópia revisada de `publish_ubuntu.py` fora do
checkout com Python isolado. Não use o publicador com código de origem
desconhecida, no hook do desenvolvedor ou em uma máquina compartilhada.

O executor exige o checkout limpo na raiz, origin HTTPS de
`Malnati/agent-code-toolkit`, Git em `/usr/bin` e o laboratório preparado.
O único PAT lido é `AGENT_CODE_TOOLKIT_PAT`. Restrinja-o a este repositório
com leitura de conteúdo e pull requests e escrita em **Commit statuses**.
Para criar a regra dedicada, também é necessária escrita em **Administration**.
O publicador ignora credenciais de outros projetos.
Nunca passe o token ao Compose, ao serviço de desenvolvimento ou aos testes.

### Diagnóstico da rede e acesso pelo container

Use uma imagem local revisada do laboratório que tenha curl 7.84 ou superior
em `/usr/bin/curl` e a CA da rede atual. Verifique a origem e o ID da imagem
antes de usar credenciais. A opção `--api-image` inicia um container
descartável por operação, sem montar checkout ou socket, com sistema de
arquivos somente para leitura. A autenticação segue pela entrada padrão
do curl. Nenhum PAT vai para o ambiente ou a linha de comando do container.
O host coordena Git e Docker. Sem essa opção o cliente usa `/usr/bin/curl`
do host. Os dois caminhos preservam o proxy configurado.

Com `PUBLICADOR` apontando para a cópia revisada, confira a rede sem segredo.

```sh
IMAGEM=$(docker image inspect agent-code-toolkit-lab:installed --format '{{.Id}}')
python3 -I "$PUBLICADOR" --api-image "$IMAGEM" --probe
```

A consulta anônima a `https://api.github.com/user` deve retornar HTTP 401
sem identificação de aplicativo. O publicador interrompe a execução antes
de enviar o PAT se houver autenticação automática. Também recusa respostas
autenticadas que indiquem um cliente OAuth. Um 401 na sondagem não comprova
permissões do PAT. Confira o plano e o resultado da publicação separadamente.

No Codex Cloud, confirme se a variável está pronta **na máquina desta sessão**.
Salvar uma nova versão do ambiente pode deixar sessões existentes na versão
anterior. Se a sondagem indicar HTTP 200 com aplicativo, confira com o
administrador se a rede gerenciada oferece uma rota HTTPS que preserve a
autenticação do cliente para a API do GitHub. Permitir o domínio por si só
não garante essa propriedade. Na falta dessa opção, use o mesmo procedimento
em um executor autorizado com a rede apropriada.

### Conferir e publicar a revisão

Defina `PUBLICADOR` com o caminho absoluto revisado, `PR` com o número,
`BASE` e `HEAD_PR` com os SHAs completos conferidos e `EMISSOR` com o
login GitHub autorizado. Confira o plano sem gravações.

```sh
python3 -I "$PUBLICADOR" --api-image "$IMAGEM" --pr "$PR" --base "$BASE" --head "$HEAD_PR" --login "$EMISSOR"
```

Acrescente `--publish` para executar `lab-revision` e `lab-vps` sem as
variáveis de autenticação e publicar o sucesso no SHA testado. O processo
confere a identidade, a regra de PR, os pais e a árvore do merge simulado.
Exige que a árvore coincida com a validada. Atualize a branch e valide
novamente se a base avançar. O publicador rejeita mudanças de revisão e
não aceita relatórios gravados como prova de aprovação.

Na adoção inicial, use `--publish --require-status` para criar a regra
adicional `toolkit-ubuntu-main` apenas após confirmar o status publicado
na API. Ela exige a branch atualizada e o contexto em `main`. As demais
regras são mantidas. A regra por contexto não restringe a escrita a um
login individual. Limite quem pode publicar status no repositório.
Se houver recusa, confira a permissão indicada e mantenha o PR em rascunho.
Confira novamente os checks antes do merge. O publicador não faz merge.

## Checkouts opcionais

Em um arquivo Compose adicional mantido pelo consumidor, monte cada clone
em `/srv/workspaces/<nome>` com `read_only: true` e `create_host_path: false`.
No serviço `toolkit`, defina `TOOLKIT_READONLY_REPOS` com esses nomes
separados por espaços. O controle de planos exige nomes simples e recusa
caminhos. A variável só permite selecionar os nomes informados no plano.
Os mounts do Compose controlam o acesso real aos arquivos. O setup padrão
confere apenas o remoto do toolkit.
