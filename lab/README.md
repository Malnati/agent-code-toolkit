# Laboratório do Codex Cloud em Ubuntu 24.04

O serviço `codex` monta os oito checkouts **reais**, incluindo seus diretórios
`.git`, com leitura e escrita. Uma edição, troca de branch ou commit no
container afeta imediatamente o Cloud. Parar ou recriar o serviço preserva
essas mudanças. Use uma branch de teste e confira `make lab-diff` antes de
trocar de branch. Não execute comandos destrutivos para limpar o laboratório.

## Preparação

Na raiz de `agent-code-toolkit`, use Linux com Docker rootless e BuildKit,
Compose v2.24.4 ou superior, GNU Make, dpkg, jq, curl, Python 3, Git, tar e
sha256sum. O Cloud deve colocar como irmãos do toolkit os diretórios
`framey`, `framey-agents`, `framey-backend`, `framey-devops`, `framey-qa`,
`framey-sspa` e `framey-website`. Não se cria um diretório ausente.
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

- `lab-setup` é a etapa idempotente de inicialização do Cloud, já chamada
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
  privilégios e os oito repositórios. `lab-integration` repete a prova no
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
gravável contém os oito repositórios.

## Limites da prova

Os dois serviços usam UID/GID 1000, sem capabilities, com no-new-privileges
e sem o socket Docker. O perfil do Moby fixado no Makefile libera também
clone, unshare, mount, umount2 e pivot_root. Isso amplia a superfície de
syscalls e mantém as verificações de permissão do kernel. Use somente
código confiável. O bubblewrap reutiliza /proc do container. Montar uma
nova instância de procfs falhou neste ambiente. A prova avalia escrita
no filesystem. Não certifica isolamento de processos ou de rede.
