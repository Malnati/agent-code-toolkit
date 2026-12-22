# Segurança Python offline via MCP

O pacote `packages/mcp-python-security` expõe quatro ferramentas via MCP stdio
usando o SDK oficial e também funciona como CLI. Ruff e Bandit verificam padrões
Python. O ast-grep aplica regras MIT do próprio toolkit. detect-secrets faz
detecção local com verificações remotas desativadas. Trivy audita versões Python
usando uma cópia local do banco de vulnerabilidades.

A análise estrutural reutiliza o ast-grep do toolkit. Ferramentas livres sob
licenças como LGPL também são elegíveis, desde que a distribuição cumpra as
obrigações aplicáveis. Regras adicionais podem ser versionadas em
`packages/mcp-python-security/src/mcp_python_security/rules`.

## Preparação

Em uma máquina conectada, com Python 3.12, uv, curl, unzip e tar:

```sh
export PYTHON_SECURITY_TOOL_DIR="/caminho/absoluto/security-bin"
export OFFLINE_CACHE_DIR="/caminho/absoluto/trivy-cache"
uv sync --locked --python 3.12 --project packages/mcp-python-security
sh scripts/setup-python-security-tools.sh
```

O script verifica os hashes dos binários fixados e provisiona o banco Trivy.
Para provisionar uma máquina isolada, transfira esses dois diretórios e o cache
uv de uma máquina compatível. No isolamento, execute
`uv sync --offline --locked --python 3.12 --project packages/mcp-python-security`
com o cache uv transferido e um Python local. Atualize o banco periodicamente
durante o provisionamento. A análise representa os avisos da cópia local.

A auditoria usa `uv.lock`, `requirements.txt` ou dependências fixadas no
`pyproject.toml`. Para esse último, um `uv.lock` adjacente tem precedência.
Gere um lockfile para versões abertas, fontes diretas ou dependências
dinâmicas. Para requirements, forneça um arquivo resolvido com linhas
`nome==versão`. Inclua as transitivas no lockfile ou requirements para
auditá-las. Projetos com dependências e sem banco retornam erro em vez de PASS.

## Registro MCP

Use o executável da venv diretamente para impedir que o cliente tente instalar
dependências ao iniciar o servidor. Substitua os caminhos abaixo pelos caminhos
absolutos da sua instalação.

Para Codex, adicione a `config.toml`:

```toml
[mcp_servers.mcp-python-security]
command = "/checkout/packages/mcp-python-security/.venv/bin/mcp-python-security"

[mcp_servers.mcp-python-security.env]
ALLOWED_WORKSPACE_DIR = "/workspace/projeto"
PYTHON_SECURITY_TOOL_DIR = "/opt/security/bin"
OFFLINE_CACHE_DIR = "/opt/security/trivy-cache"
```

### Ativação opcional na conta Codex da VPS

Para análise de snippets e arquivos no checkout do próprio toolkit, a conta
operacional pode habilitar `mcp-python-security` explicitamente. O instalador
normal não o habilita. A preparação requer Ubuntu, uma conta sem root,
um checkout confiável, jq, uv, Python 3.12 e o deployment padrão em
`~/.local/agent-code-toolkit` com Codex e ast-grep. Execute no terminal
independente da conta quando o perfil restrito recusar esse comando.

```sh
sh scripts/setup-python-mcp.sh --install
sh scripts/setup-python-mcp.sh --check
```

A instalação resolve o ambiente do pacote pelo lock em uma venv privada,
sem instalação editável. Precisa de rede ou cache uv previamente preparado.
A raiz permitida é o diretório do toolkit usado na instalação. O servidor
é iniciado com ambiente limpo. O comando de registro usa a
[CLI oficial do Codex](https://developers.openai.com/codex/mcp/).
Registros conflitantes, desabilitados ou ilegíveis exigem revisão manual.
A segunda execução confere o registro e a análise de uma cópia temporária
do arquivo de identificação do pacote. A opção `--check` não instala nada.

Abra outra sessão Codex na mesma conta e confira as ferramentas com
`/mcp`. Teste `scan_python_snippet` e `scan_python_file` no checkout.
O teste da CLI não comprova que o cliente já carregou a integração.
Mantenha a auditoria de dependências em `sh scripts/check-python-security.sh
--offline-ci` com Trivy preparado. A ativação não instala Trivy, não cria
permissões de shell e não habilita acesso aos outros clones.

Para desfazer, confira o nome e a origem do registro com `--check` e,
se ele for o seu, use `codex mcp remove mcp-python-security`. A venv em
`~/.local/share/agent-code-toolkit/python-security` é preservada. Para uma
nova preparação, confirme que o servidor foi removido e mova o diretório
anterior para um backup privado antes de repetir a instalação.

## Uso

- `scan_python_snippet` recebe código Python antes da gravação no workspace.
- `scan_python_file` verifica um arquivo `.py` ou `.pyi`.
- `scan_python_project` adiciona a auditoria das dependências locais.
- `explain_and_remediate_rule` dá a remediação e o CWE das regras no catálogo local.

Caminhos relativos são interpretados a partir de `ALLOWED_WORKSPACE_DIR`.
A análise usa uma cópia temporária e ignora symlinks durante a descoberta do
projeto. O servidor não executa o código recebido. As respostas omitem trechos
de código e valores de segredos. A contagem inclui todas as severidades.
A lista é filtrada pelo limiar e limitada a 30 achados e cerca de 9 KB. O
campo `omitted` informa quantos achados acima do limiar ficaram de fora.

Configure `SEVERITY_THRESHOLD` para alterar o padrão `MEDIUM`. O projeto aceita
`LOW`, `MEDIUM`, `HIGH` e `CRITICAL`; `MEDIUM` usa o padrão do servidor quando
há uma configuração explícita no ambiente.

## Verificação local e CI

```sh
packages/mcp-python-security/.venv/bin/python -m pytest -q packages/mcp-python-security/tests
sh scripts/check-python-security.sh
```

O hook local `python-security` mantém a chamada sem argumentos. Caso use
pre-commit, prepare-o previamente e rode `pre-commit run python-security --all-files`.
O gate falha para achados HIGH/CRITICAL e para verificações incompletas.
Na transição, o job existente provisiona ferramentas e dados e chama a
mesma validação de commit disponível no clone Linux.

### Validação local do commit no Linux

Execute em um clone **confiável** do toolkit após a preparação acima, com
Python 3.12, Git, ShellCheck, util-linux com `unshare --map-current-user` e
suporte a namespaces de usuário e rede. Escolha um checkout com o código
do scanner e a venv correspondentes à revisão que pretende validar. Mantenha
`PYTHON_SECURITY_TOOL_DIR` e `OFFLINE_CACHE_DIR` em caminhos absolutos de
confiança. Confira a atualidade da base do Trivy no provisionamento.

```sh
sh scripts/check-python-security.sh --offline-ci
```

Para uma revisão de PR, obtenha o SHA esperado da fonte autorizada quando
selecionar o candidato. Guarde esse valor antes de iniciar a validação.
Use a mesma revisão que o executor deve testar, inclusive quando a revisão
for o resultado da combinação da base com o head. Não substitua o SHA
esperado por uma leitura tardia da branch.

```sh
sh scripts/check-python-security.sh --offline-ci --expect-commit "$SHA_CANDIDATO"
```

Com o executor Python pre-commit 4.5.1 já instalado no clone confiável,
a etapa manual abaixo exige o mesmo SHA. Ela usa o isolamento sem elevação
e os diretórios de ferramentas e cache já provisionados. Não baixa ferramentas
nem atualiza a base. Use o identificador explícito para separar a auditoria
do commit da verificação `python-security` dos arquivos de trabalho.

```sh
export TOOLKIT_EXPECT_COMMIT="$SHA_CANDIDATO"
pre-commit run toolkit-offline-security --hook-stage manual --all-files --verbose
```

A opção exige o hash completo em minúsculas (40 ou 64 dígitos hexadecimais).
Abreviações, nomes de branches, expressões Git e argumentos extras são
recusados. O modo sem `--expect-commit` seleciona o HEAD no início da análise.
A chamada sem argumento continua examinando o checkout para o pre-commit.

O modo local executa as verificações do job de segurança do Python sem
instalar ferramentas, baixar uma base ou solicitar sudo. A preparação com
`uv sync --locked` e os downloads verificados continuam em uma etapa separada.
Além dos pré-requisitos anteriores, prepare jq 1.6 ou superior, GNU date e
sha256sum no executor Ubuntu. Use um cache privado, de origem confiável,
sem atualização concorrente, e confira o relógio do sistema. O controle
usa os [metadados publicados pelo Trivy](https://github.com/aquasecurity/trivy-db/blob/main/pkg/metadata/metadata.go).
Adotamos o instante de `NextUpdate` como limite exclusivo para aprovação.

1. Abre um namespace de rede como o usuário atual, em ambiente limpo, e
   compara a identidade com a do namespace original. Uma recusa do kernel
   ou a ausência de isolamento encerra a operação sem executar os analisadores.
2. Resolve o HEAD dentro desse ambiente. Se houver divergência em relação
   ao SHA esperado, falha antes de executar os analisadores.
   Exporta os objetos originais com o mesmo leitor usado pela suíte, pelos
   pacotes e pelo teste de instalação. Ignora transformações do checkout,
   objetos de substituição, edições locais e o índice do desenvolvedor.
   Recusa links, submódulos, arquivos .env e variantes privadas .env.* em
   qualquer nível. O arquivo .env.example permanece disponível.
3. Antes de executar os verificadores, exige arquivos regulares, sem links,
   e exatamente um documento JSON de versão 2. Interpreta `UpdatedAt` e
   `NextUpdate` em UTC com sufixo Z, na resolução de segundos. Aceita
   frações de até nove dígitos. Exige `UpdatedAt <= agora < NextUpdate`.
   Data do download e horário do arquivo não renovam o prazo. Em caso de
   recusa, confira o relógio e provisione a base em ambiente conectado.
4. Executa ShellCheck nos dois scripts de segurança, pytest no pacote do
   MCP e o scanner Python com limiar HIGH. Para na primeira falha. Emite um
   resumo com SHA em caso de sucesso ou orientação para a etapa com falha.
   Códigos não zero impedem aprovação. O diretório temporário é removido
   ao sair normalmente ou por falha nas verificações.
5. Compara os dois arquivos com os hashes SHA-256 calculados antes dos
   testes e revalida o prazo. A comparação identifica alterações persistentes
   entre as leituras. Não autentica a origem nem detecta uma troca desfeita
   entre elas.
6. Confere o HEAD novamente após a auditoria. Se tiver mudado ou não puder
   ser consultado, recusa o resultado. Confirme a revisão e repita o comando.
   Essa conferência não bloqueia mudanças posteriores na branch.

O job `offline-security` usa `GITHUB_SHA` como revisão esperada e o checkout
não persiste a credencial. A seleção de eventos durante a transição permanece
inalterada. Apenas no executor descartável, o job acrescenta `--sudo-net`
após `--expect-commit SHA`. Essa opção exige a revisão completa e uma conta
com UID e GID diferentes de zero. O executor usa `sudo -n` para criar o
namespace com `/usr/bin/unshare`, que volta ao UID e GID da conta antes
de executar `env` e o shell. A validação confere ambos os IDs e a troca
de namespace antes de ler o commit. A recusa interrompe a execução.

No clone local e na VPS, use os comandos sem essa opção. Não há tentativa
automática de elevar privilégios. Se o kernel recusar o isolamento local,
use um ambiente Linux compatível e mantenha a validação pendente.

Use o SHA impresso ao registrar o resultado no PR. Se a revisão mudar,
repita a validação. O isolamento é de rede. Os arquivos do usuário continuam
sujeitos às permissões do sistema. Não execute revisões não confiáveis neste
ambiente. Para código externo, use um executor descartável sem credenciais.

O comando sem argumentos conserva a saída JSON do scanner e o escopo do
checkout para o pre-commit. A validação do HEAD é explícita, pois executar
essa modalidade antes do commit examinaria a revisão anterior. Ainda não há
publicação automática de status ou remoção do workflow existente.
