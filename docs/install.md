# Instalação para Codex Cloud e VPS Ubuntu

## Codex em servidor Ubuntu (VPS)

Em Ubuntu 24.04 ou posterior, escolha `codex-vps-development` para instalar a
[política de desenvolvimento](agents.md#perfil-restrito-codex-na-vps) ou
`codex-vps` para o perfil restrito básico. Ambos aceitam `check`, `install`,
`upgrade` e `doctor`, com os mesmos controles de segurança. Escolha uma conta
não root existente. O instalador consulta o cadastro do sistema para localizar
seu diretório pessoal. O prefixo padrão é `~/.local/agent-code-toolkit` da
conta-alvo. Use `--prefix` para atualizar um prefixo existente em outro
subdiretório dessa conta.

```sh
sh install/install.sh install --deployment codex-vps-development --target-user dev --dry-run
sudo sh install/install.sh install --deployment codex-vps-development --target-user dev \
  --yes --approve-deps SHA_DO_PLANO
```

Para migrar uma VPS existente, substitua `install` por `upgrade` nos dois
comandos. Confira o nome do deployment no plano e mantenha a mesma seleção
na aplicação. O SHA aprova as dependências MCP. A opção `--repo` trata
somente da adesão do checkout e não troca a política de usuário.

O plano mostra destinos, versões e hashes. Gere-o como a conta-alvo ou como
root, sem baixar artefatos. `install` e `upgrade` começam como root para
provisionar pacotes do Ubuntu (`bubblewrap`, `ca-certificates`, `curl`, `git`,
`python3`, `ripgrep`, `tar`, `tmux`, `unzip`, `xz-utils`). Os downloads de
runtimes e a configuração do Codex operam como o usuário-alvo. O instalador
reaproveita versões compatíveis do Codex CLI, Node.js e uv; para instalações
novas, verifica o SHA-256 em `manifest/sources.lock`. Python 3.13 para os MCPs
vem do uv quando ausente. O mesmo hash vale para `upgrade` se a seleção e os
destinos forem idênticos.

Para habilitar a validação de checkouts, passe `--workspace-root /srv/workspaces`
ao `install` ou `upgrade`. Use o caminho absoluto do diretório que contém os
checkouts como filhos diretos. O plano mostra a raiz selecionada e a aplicação
confere se a conta-alvo consegue listar e acessar esse diretório. O prefixo
gerenciado guarda a raiz em `share/agent-code-toolkit/state/workspace-root`. Um
upgrade sem a opção preserva a raiz configurada.

Faça login no Codex diretamente na VPS como o usuário-alvo (`<prefixo>/bin/codex login`
ou com `<prefixo>/bin` no `PATH` da sessão). SSH é opcional para administração.
Use o Codex Cloud ou a VPS Ubuntu com o checkout autorizado ou o conector
GitHub disponível na sessão. Publique cada mudança em PR sem aguardar
aprovação. Mantenha o PR em rascunho enquanto houver validações pendentes.

Como o usuário-alvo, confira o estado com um ambiente mínimo:

```sh
PATH="$HOME/.local/agent-code-toolkit/bin:$PATH" \
  "$HOME/.local/agent-code-toolkit/bin/toolkit-doctor"
```

Para aderir um checkout posteriormente, execute como o usuário-alvo:

```sh
sh install/install.sh install --deployment codex-vps-development --target-user dev \
  --repo /caminho/do/checkout --template python --dry-run
sh install/install.sh install --deployment codex-vps-development --target-user dev \
  --repo /caminho/do/checkout --template python --yes
```

O perfil padrão é `auto`. `upgrade --repo` também atualiza a CI do checkout. Use `typescript` para selecionar esse template explicitamente. O instalador sempre usa
`mantis-init` em modo `adapt-existing`: preserva a política existente e
sincroniza apenas o bloco MANTIS (`<!-- BEGIN MANTIS-CODEX -->`) no `AGENTS.md`
raiz, mesmo quando `.ls-lint.yml` já existe.

Serena passa a preferir o BasedPyright do prefixo na descoberta de Python. A
adesão de um checkout Python corrige a seleção ausente, vazia ou dependente do
download padrão do Pyright. As opções locais de Serena ficam em `~/.serena` e
`.serena/`, com a configuração do checkout excluída do Git.

O `PreToolUse` do perfil restrito mantém consultas Git de leitura, o diagnóstico
`<prefixo>/bin/toolkit-doctor` sem argumentos e a validação read-only de
diretórios:

```sh
/home/dev/.local/agent-code-toolkit/bin/toolkit-doctor --workspace organizacao/repo --path docs/team/draft
```

O diagnóstico consulta o remoto GitHub `origin` local de cada checkout sob a
raiz configurada. Mostra o slug canônico e, quando só o nome do repositório
coincide em um único checkout, identifica o resultado como candidato. A
validação usa a política `.ls-lint.yml` da raiz Git em uma área temporária. O
código `0` indica validação concluída, `1` indica infrações e `2` indica que a
validação não pôde ser executada.

No Linux, as [regras nativas do Codex](https://learn.chatgpt.com/docs/agent-configuration/rules)
são instaladas apenas quando o perfil restrito usa o home dedicado
`CODEX_HOME="$HOME/.codex-mantis"`. Não aponte o perfil padrão para esse
diretório. Homes legados ou compartilhados não recebem o arquivo: nesses homes,
o `PreToolUse` continua decidindo pelo contexto completo da chamada. Para
pré-visualizar a configuração no home dedicado:

```sh
CODEX_HOME="$HOME/.codex-mantis" CODEX_RESTRICTED_PROFILE=1 \
  python3 -B install/render_config.py --engine codex --prefix "<prefixo>" --dry-run
```

Remova `--dry-run` para gravar a configuração no home dedicado. A sessão
restrita precisa usar esse mesmo `CODEX_HOME` e carregar os hooks e os
servidores MCP desse home.

A busca literal usa `grep -F -- padrão arquivo...` ou
`rg -F -- padrão arquivo...`. Se `RIPGREP_CONFIG_PATH` estiver definido, use
`rg --no-config -F -- padrão arquivo...`. Cada alvo precisa ser um arquivo
regular, com extensão `.md`, `.rst`, `.adoc` ou `.log` tanto no caminho
informado quanto no destino resolvido. Não combine a busca com outras chamadas,
redirecionamentos ou recursão. Execute os testes disponíveis em um checkout
autorizado e acompanhe as validações restantes na CI. Preserve os hooks e
respeite as restrições do shell ao publicar.

Um hook restrito existente no `$CODEX_HOME` (por padrão `~/.codex`) mantém o
modo restrito em instalações e upgrades comuns. Os comandos existentes no mesmo
prefixo e seus registros de confiança são preservados; revise novos comandos em
`/hooks` antes de confiar. O instalador só acrescenta as chaves de política
ausentes em `config.toml` e nos `*.config.toml` existentes. TOML inválido ou
chave incompatível interrompem a instalação antes de escrever. Revise
`approval_policy` e `sandbox_mode` separadamente: o instalador não os altera.

O `toolkit-doctor` verifica o registro, a resposta de cada MCP (`ast-grep` e
`serena`), as políticas globais e a confiança dos hooks gerenciados no Codex.

### Confirmar o deployment instalado

Ao concluir `install` ou `upgrade` da VPS, o instalador confere a política
ativa e grava o nome do deployment em
`<prefixo>/share/agent-code-toolkit/state/codex-deployment`. Simulações e
operações com `--repo` preservam esse registro.

Execute `<prefixo>/bin/toolkit-doctor` sem argumentos. Para o perfil de
desenvolvimento, procure a mensagem `Política verificada para codex-vps-development.`
e confira o resultado final dos hooks e dos MCPs. O diagnóstico compara a
seção de desenvolvimento em `AGENTS.md` com o texto distribuído. Em instalações
antigas sem registro, identifica o perfil pelo bloco gerenciado. Instruções
pessoais fora desse bloco não selecionam o deployment.

Para exigir um perfil específico, inclusive ao verificar uma instalação antiga,
execute como a conta-alvo com o prefixo da instalação.

```sh
sh install/install.sh doctor --deployment codex-vps-development \
  --target-user "$(id -un)" --prefix "$HOME/.local/agent-code-toolkit"
```

Se o registro for inválido, o perfil divergir ou a política de desenvolvimento
estiver incompleta, o diagnóstico retorna erro sem imprimir o conteúdo do
arquivo. Confira o perfil escolhido e as instruções locais antes de simular o
upgrade. O diagnóstico não reescreve a política.

### Upgrade da conta sem APT

Em Ubuntu já provisionado, o próprio usuário não root pode atualizar uma
instalação existente com `--user-only`. Execute no checkout confiável da
revisão aprovada. A opção pertence somente ao comando `upgrade` com
`codex-vps-development`, sem `--repo`. Omita `--prefix` para o caminho padrão.
Use os mesmos argumentos na simulação e na aplicação.

```sh
sh install/install.sh upgrade --deployment codex-vps-development \
  --target-user "$(id -un)" --user-only --dry-run
```

Confira os destinos do plano e substitua `SHA_DO_PLANO` pelo valor aprovado.

```sh
sh install/install.sh upgrade --deployment codex-vps-development \
  --target-user "$(id -un)" --user-only --yes --approve-deps SHA_DO_PLANO
"$HOME/.local/agent-code-toolkit/bin/toolkit-doctor"
```

O instalador verifica a conta, o prefixo anterior, pacotes do Ubuntu,
util-linux e a versão do Python antes de chamar a etapa de usuário em
ambiente limpo. O plano identifica as dependências MCP. Essa modalidade pode
baixar runtimes e dependências do usuário. Não chama APT nem runuser.
Se faltar pacote do sistema, peça o provisionamento ao administrador e
repita a simulação. Uma atualização concorrente falha sem aguardar.

O upgrade mantém os hooks restritos. Execute em terminal autorizado como
a conta alvo. Confira o diagnóstico e abra nova sessão para validar a
política. O comando não autoriza edição fora do checkout nem libera novos
comandos no shell do Codex.

## Mensagem de commit no clone do toolkit

O hook local `commit-msg` é opcional por clone e opera no Git do desenvolvedor.
O arquivo `.pre-commit-config.yaml` registra a etapa no executor Python
pre-commit. A verificação de segurança Python anterior mantém seu filtro de
arquivos. Não há alteração automática dos sete clones Framey, da autenticação
ou dos hooks do Codex.

No Ubuntu com Git, Python 3.12, uv, coreutils e iconv, prepare a ferramenta
e a venv do projeto em um clone confiável. Faça isso antes de ficar offline.

```sh
uv sync --locked --python 3.12 --project packages/mcp-python-security
uv tool install pre-commit==4.5.1
pre-commit validate-config
git config --show-origin --get-all core.hooksPath
git rev-parse --git-path hooks/commit-msg
```

A consulta de `core.hooksPath` retorna 1 sem saída quando não há configuração.
Se houver configuração, hook anterior, link ou diretório compartilhado por
worktrees, preserve o estado e revise a integração existente. Para um clone
com diretório padrão livre, ative apenas a nova etapa com
`pre-commit install --hook-type commit-msg`. Para desfazer a instalação própria
inalterada, use `pre-commit uninstall --hook-type commit-msg`. Não sobrescreva
hooks personalizados. A instalação desta etapa não ativa o pre-push.

A validação exige o arquivo regular `COMMIT_EDITMSG` deste checkout e texto
UTF-8 com conteúdo, sem bytes NUL. Aceita mensagens em várias linhas. Usa
o detect-secrets 1.5.0 fixado no lock do MCP Python, com verificações de rede
desativadas e sem exceção por comentário na mensagem. O scanner recebe uma
cópia privada temporária e ambiente limpo. O hook omite a mensagem, diagnósticos
brutos e valores detectados. Em caso de recusa, remova dados privados ou
repare a venv e tente o commit novamente. O scanner é heurístico. Revise
o texto antes da publicação.

Para testar sem alterar os hooks do checkout, execute
`sh tests/test-commit-msg.sh` com mocks ou use o ensaio abaixo, que instala e
remove o hook em um repositório descartável com Git e scanner reais.

```sh
TOOLKIT_GIT_INTEGRATION=1 uv run --no-project --with pre-commit==4.5.1 \
  --with detect-secrets==1.5.0 sh tests/test-commit-msg.sh
```

O hook local cobre commits feitos pelo Git nesse clone. Commits por API
e merges externos ainda exigem verificação independente.

## Índice antes do commit no toolkit

A etapa `toolkit-index` usa o índice efetivo informado pelo Git, inclusive
em commits parciais. O hook lê os objetos modificados e adicionados, obtém
a configuração de nomes do índice e compara o estado antes e depois. As
verificações não alteram a seleção do commit. Uma edição posterior no disco
não corrige um segredo que já entrou no índice. Prepare a correção com
`git add -- caminho` e confira com `git diff --cached --stat`.

A etapa verifica todos os nomes do índice, inclusive os de arquivos já
rastreados. Recusa arquivos privados `.env` e `.env.*` em qualquer diretório.
A exceção de nome `.env.example` continua sujeita ao scanner. Para entradas novas ou
modificadas, também recusa links simbólicos, submódulos e caminhos com
caracteres de controle. Exclusões podem remover entradas indevidas.
Se o índice contém `.ls-lint.yml`, o ls-lint valida os nomes alterados com
essa configuração. O hook lê o conteúdo dos objetos com `git cat-file`,
sem filtros do checkout. Só os blobs alterados seguem para o scanner em
um ambiente temporário privado. A busca de segredos nos blobs é heurística. A auditoria
de segurança Python continua separada.

Prepare a venv e o pre-commit como descrito acima. Confira a configuração
de hooks e o destino de `git rev-parse --git-path hooks/pre-commit`. Em um
clone confiável com o destino padrão livre, ative com
`pre-commit install --hook-type pre-commit`. Para remover apenas a instalação
própria inalterada use `pre-commit uninstall --hook-type pre-commit`.
Não substitua hooks existentes. Para ensaiar sem instalar no checkout,
use `sh tests/test-index.sh` ou o comando de integração com ls-lint 2.3.2
no PATH.

```sh
TOOLKIT_GIT_INTEGRATION=1 uv run --no-project --with pre-commit==4.5.1 \
  --with detect-secrets==1.5.0 sh tests/test-index.sh
```

## Política nativa do Codex no clone

O hook manual `toolkit-native-policy` executa os quatro casos de
`execpolicy check` da política restrita, inclusive quando a instalação
alvo for de desenvolvimento. Ele confere as duas recusas de busca
estrutural e a ausência de regras correspondentes nas duas buscas
literais em documento explícito. Nenhuma busca de exemplo é executada.

Em um clone confiável no Ubuntu, use jq, GNU coreutils, tar, gzip e a
versão de pre-commit indicada acima. Durante o provisionamento conectado,
obtenha o pacote oficial correspondente à arquitetura do executor.
Confira a versão, URL, nome e digest na entrada `codex` de
`manifest/sources.lock` por uma fonte confiável. Guarde o arquivo
`.tar.gz` fora do checkout. A validação local aceita um caminho absoluto,
confere o SHA-256 de uma cópia privada antes de extrair e usa um HOME
temporário sem credenciais. O verificador não baixa nem instala o Codex.
Para código de terceiros, use um executor descartável sem credenciais.

```sh
export TOOLKIT_CODEX_ARCHIVE=/caminho/absoluto/codex.tar.gz
export TOOLKIT_EXPECT_COMMIT="$SHA_CANDIDATO"
pre-commit run toolkit-native-policy --hook-stage manual --all-files --verbose
```

O hook exige o SHA completo selecionado na revisão e verifica o HEAD antes
e depois da execução. Usa as regras e o manifesto do commit em cópia
privada, mesmo com edições no índice e no checkout. O comando direto
equivalente é `sh scripts/check-candidate.sh --native-policy`.
O diagnóstico avulso `sh scripts/check-native-policy.sh` lê os arquivos de
trabalho e não comprova o resultado de um commit. A etapa é manual para permitir
a publicação parcial em Draft. Antes de aprovar a integração, valide a
revisão candidata em checkout limpo e registre o resultado. O teste
`sh tests/test-native-policy.sh` usa um pacote simulado e não certifica
o binário real nem a configuração instalada no servidor.

## Suíte, pacotes e instalação no commit selecionado

Use um clone confiável em Ubuntu com as ferramentas fixadas disponíveis em
caminhos absolutos no PATH. Exporte o SHA completo do candidato escolhido
durante a revisão. Para uma combinação de PR use o SHA da combinação.
Os três hooks abaixo do executor Python pre-commit exigem que o HEAD seja
essa revisão antes e depois de executar os testes.

```sh
export TOOLKIT_EXPECT_COMMIT="$SHA_CANDIDATO"
uv run --no-project --with mcp==1.26.0 --with pre-commit==4.5.1 \
  --with detect-secrets==1.5.0 pre-commit run toolkit-suite --hook-stage manual --all-files --verbose
pre-commit run toolkit-packages --hook-stage manual --all-files --verbose
pre-commit run toolkit-installation --hook-stage manual --all-files --verbose
```

No ambiente provisionado também é possível executar os modos `--suite`,
`--packages` e `--installation` de
`sh scripts/check-candidate.sh` com a mesma variável. Os
comandos trabalham em cópias temporárias independentes, com HOME, caches e
prefixos privados. Alterações preparadas, edições locais e arquivos não
rastreados não entram no candidato. A rotina recusa links, submódulos e
arquivos privados de ambiente rastreados. Não inclua credenciais no clone.

- A suíte exige ShellCheck, Git, Ruff, ls-lint e ast-grep no PATH e as
  dependências Python acima. Ela recria um índice descartável a partir dos
  objetos do commit para o lint de shell e executa `sh tests/run.sh` com
  similaridade e integração Git habilitadas. A saída inclui a contagem de
  grupos e a revisão. Resumo ausente ou inválido reprova a etapa. A cópia
  temporária isola arquivos, mas executa código com as permissões do usuário.
  Confira o executor e a configuração em um clone confiável antes de rodar.
- A etapa de pacotes executa npm ci com lock e sem scripts de instalação, typecheck e
  testes do gate TypeScript e do analisador TypeScript. O analisador Python
  usa uv com lock obrigatório e descoberta de testes unitários.
- A etapa de instalação verifica pré-requisitos, simula o perfil minimal, confere o
  inventário e faz uma instalação full para Codex em HOME temporário. Em
  seguida confere o prefixo instalado. Não muda a instalação operacional.

As etapas podem precisar de rede para obter dependências. Falha de download,
timeout ou ferramenta ausente impede a aprovação. O isolamento temporário
protege os arquivos locais contra efeitos normais da instalação. Para código
de terceiros, use uma máquina descartável sem credenciais. A auditoria Python
em namespace sem rede e o ensaio de deployment da VPS continuam separados.

## Pre-push do projeto

### Instalação local isolada por clone

Em um clone confiável com Git 2.31 ou superior, Python 3.12+ e o toolkit no
PATH, use o modo local para instalar somente a cópia do pre-push Python
distribuída pelo toolkit. Revise as regras do projeto e o executável
`code-check` com suas dependências antes de ativar. A partir do checkout
do toolkit, use `bin/mantis-init` em lugar de `mantis-init`.

```sh
mantis-init --local-pre-push plan /caminho/do/clone
mantis-init --local-pre-push install /caminho/do/clone
mantis-init --local-pre-push status /caminho/do/clone
```

O último argumento pode ser um subdiretório do clone. O plano não grava
arquivos. A instalação é explícita em cada clone e pode ser repetida.
O comando preserva a configuração Git e os arquivos versionados. Ele não
executa a geração de templates, não cria workflows e não migra nem desativa
os que já existirem. A adesão convencional por `--repo` continua separada.

O destino é `.git/hooks/pre-push`. Um segundo link físico para o mesmo
arquivo em `.git/hooks/.agent-code-toolkit-pre-push` identifica a instalação.
O status exige que ambos sejam arquivos regulares, executáveis, com a mesma
identidade e conteúdo igual ao modelo distribuído. O modo local recusa
hooks sem registro, links simbólicos, diretório Git indireto, repositório
bare, worktrees compartilhadas, variáveis que redirecionam o repositório
e qualquer configuração de `core.hooksPath`. Preserve configurações e hooks
personalizados. Nesses casos, revise manualmente a integração.

Para desfazer uma instalação íntegra, execute

```sh
mantis-init --local-pre-push remove /caminho/do/clone
```

A remoção pode ser repetida. Remova a cópia com a versão que a instalou
antes de substituir o modelo por outra versão. Se o conteúdo divergir,
preserve ambos os arquivos e investigue a alteração antes de prosseguir.

O hook chama `code-check .` no diretório de trabalho e propaga a falha ao
Git. Regras ausentes podem deixar etapas sem cobertura. Confirme a política
do projeto e execute `code-check .` na raiz antes do primeiro push. O hook
não certifica o SHA enviado, não se aplica a alterações pela API e não
substitui as validações integrais de merge. Use um ambiente sem segredos
para os hooks e limite credenciais ao helper de autenticação.

### Preparação pelo mantenedor

Na raiz de um projeto existente, escolha `python` ou `typescript`. O perfil
`adapt-existing` preserva as configurações existentes. Para um projeto novo,
omita `--profile adapt-existing` para gerar o template completo.

```sh
mantis-init . --template python --profile adapt-existing --dry-run
mantis-init . --template python --profile adapt-existing
git add --chmod=+x -- .githooks/pre-push
git ls-files --stage -- .githooks/pre-push
```

Confira o modo `100755`, revise as alterações e publique o hook junto com as
configurações do projeto. O gerador preserva o hook e o arquivo `mantis.yml`
mesmo com `--force`. Se houver um hook próprio, integre `code-check .` nele e
propague qualquer falha. O gerador não altera a configuração do Git.
Em projetos com regras de nomes para diretórios, inclua `.githooks` e, se
necessário, `.github` na lista `ignore` da política `.ls-lint.yml`.
Se o projeto já usa Ruff ou Prettier, exclua o diretório gerado
`.agent-code-toolkit` em `extend-exclude` do Ruff ou em `.prettierignore`.

### Ativação para quem desenvolve

Use apenas em projetos confiáveis. O Git pode executar qualquer hook
presente em `.githooks`, inclusive durante o checkout. Esse diretório substitui
o diretório padrão `.git/hooks` e prevalece sobre um `core.hooksPath` global.
Se já usa hooks locais ou globais, confira o caminho efetivo com
`git rev-parse --git-path hooks` e integre as verificações antes de trocar.

Para um clone novo, passe `-c` **depois** de `clone` para persistir a opção.

```sh
git clone -c core.hooksPath=.githooks https://github.com/organizacao/projeto.git
```

Para um clone existente, após revisar os hooks, execute na raiz do projeto

```sh
git config --local core.hooksPath .githooks
git config --local --get core.hooksPath
test -x .githooks/pre-push && .githooks/pre-push
```

Para desfazer, restaure o valor local anterior ou, se não havia um,
execute `git config --local --unset core.hooksPath`.

O clone não instala dependências. Disponibilize Python 3.12+ e o diretório
`bin` do perfil `minimal` no `PATH` do terminal ou cliente Git. Para TypeScript,
execute `npm ci` com o lockfile do projeto. O hook procura ESLint e Prettier
também em `node_modules/.bin`. Não baixa ferramentas.

A cada push, `code-check .` examina a árvore de trabalho atual, inclusive
alterações locais, conforme a configuração de ls-lint, Ruff, BasedPyright,
Prettier, ESLint e ast-grep. Uma falha ou ferramenta ausente bloqueia o envio.
Para ver os detalhes, execute o comando indicado no diretório do projeto.
Se enviar outra branch ou tag, o conteúdo enviado pode diferir do checkout.

### Verificação obrigatória no GitHub

O [workflow de qualidade por perfil](#ci-nos-projetos-github) continua ativo
nos projetos GitHub. Para gerar também `.github/workflows/mantis.yml` nos
templates `python` e `typescript`, acrescente `--github-actions` ao
`mantis-init` e versione o arquivo. O workflow executa `code-check .` em
pull requests e na fila de merge. Usa uma revisão fixa do toolkit, instala
as dependências com `uv sync --locked` quando há `uv.lock` e usa `npm ci`
quando há `package.json`. Adapte esses passos se usar outro gerenciador.

Depois da primeira execução, marque **MANTIS code-check** como obrigatório
nas regras de proteção da branch de destino e exija pull requests. Essa
configuração é feita no GitHub de cada projeto. O hook local pode ser
ignorado com `git push --no-verify` ou ficar inativo em clones comuns.

## Instalação portátil em Linux

Requer Python 3.12+, Node.js 22.18+, npm, uv, curl, tar e unzip. Use um prefixo
de usuário, sem `sudo`.

```sh
sh install/install.sh check --profile minimal
sh install/install.sh install --profile minimal --yes
sh install/install.sh install --profile full --agents codex --yes
sh install/install.sh doctor
```

`minimal` instala analisadores, MANTIS, `ls-lint`, `ast-grep`, `ruff` e
`basedpyright`. `full` também registra os MCPs públicos `ast-grep` e `serena`
para o Codex. Nenhum serviço de memória ou componente privado é instalado.
Configure MCPs opcionais em `~/.codex/config.toml` fora dos blocos gerenciados.

Opções: `--prefix DIR`, `--profile minimal|full`, `--agents codex`, `--dry-run`,
`--yes`. `PREFIX`, `PROFILE` e `AGENTS` fornecem defaults equivalentes (com
`AGENTS=codex`). Reinicie o Codex depois de instalar para carregar hooks e MCPs.

```sh
sh install/install.sh install --profile full --dry-run --yes
sh install/install.sh install --profile full --prefix "$HOME/.agent-toolkit" --yes
sh install/install.sh uninstall --yes
```

O guard MANTIS requer `.ls-lint.yml` no repositório. Prettier/ESLint são
exigidos apenas quando o projeto declara a configuração correspondente.
JSON/TOML inválido falha fechado: corrija manualmente e repita. Hooks externos e
configurações do Codex fora das entradas gerenciadas são preservados.

A desinstalação remove arquivos e entradas gerenciados pelo toolkit. Ferramentas
externas pinadas permanecem no prefixo para preservar outros usos. Backups e
dados externos não são removidos.

Valide scripts POSIX com `sh .github/scripts/lint-shell.sh`. O linter usa
`shellcheck -s sh` nos `.sh` versionados e nos lançadores de shell de `bin/` e
dos pacotes. Execute `sh tests/run.sh` para a suíte offline completa.

## CI nos projetos GitHub

Informe o checkout ou um subdiretório ao instalador. A instalação e o upgrade
portáteis aceitam os mesmos argumentos de projeto que o deployment `codex-vps`.

```sh
sh install/install.sh install --repo /projetos/loja --dry-run
sh install/install.sh install --repo /projetos/loja --yes
sh install/install.sh upgrade --repo /projetos/loja --yes
```

O instalador reconhece um `origin` de github.com via HTTPS ou SSH. O plano lista
a evidência por componente, as ferramentas selecionadas, os pré-requisitos
ausentes e os arquivos a gravar ou preservar. A descoberta usa o índice e os
arquivos locais novos aceitos pelo Git. Ela não executa código do destino.
`mantis-init` usa o mesmo mecanismo. O argumento `--template` seleciona a
política MANTIS de nomes e scaffolding. Em monorepos, os checks são escolhidos
por componente, inclusive quando há diversas aplicações Django.

| Perfil | Verificações |
| --- | --- |
| Python | Ruff, regras AST, BasedPyright quando configurado e a CLI de segurança Python com dependências auditáveis. |
| Django | Verificações Python e `manage.py check` com ambiente preparado por lock uv ou requirements com versões fixadas. |
| TypeScript | Regras AST, script de typecheck ou compilador do projeto, ESLint e Prettier conforme configuração. |
| SSPA | Identificação de single-spa ou adaptador pelo manifesto, política de nomes para microfrontends e checks do pacote. |
| Documentação e runbooks | Política MANTIS de nomes com ls-lint. |

Versione `.agent-code-toolkit/`, o workflow e as configurações MANTIS geradas.
O GitHub Actions roda em cada push e pull request com permissão de leitura.
O comando `sh .agent-code-toolkit/check.sh` reproduz a etapa em Ubuntu com Git,
Python 3.12, Node.js e uv. Usa um snapshot dos arquivos no índice Git, instala
as ferramentas em um diretório temporário e prepara os pacotes npm com o
lockfile aplicável. A auditoria de dependências provisiona o banco do Trivy
antes da análise. Um check selecionado que não puder ser executado falha.

### Atualização do workflow

Os originais distribuídos em `install/ci/workflows/` são imutáveis. Para lançar
uma alteração de YAML, acrescente um arquivo com a próxima versão estável
`agent-code-toolkit-vMAJOR.MINOR.PATCH.yml` e conserve os anteriores. A seleção
compara os três números. Uma mudança de perfil atualiza o bundle mesmo se o YAML
for idêntico.

O instalador compara os bytes do workflow existente com o original **daquela
versão**. Uma cópia intacta antiga dá lugar à mais recente. Uma cópia editada
é preservada como `agent-code-toolkit-vX.Y.Z-custom.yml`. Se esse nome já
contiver outra edição, as seguintes recebem `-custom-2.yml`, `-custom-3.yml`
e assim por diante. Um workflow legado sem versão ou com versão antiga
desconhecida também é preservado. Uma versão instalada superior suspende a
atualização de CI até o toolkit alcançar essa versão.

O GitHub também executa os workflows `-custom.yml` conforme seus gatilhos.
O inventário `.agent-code-toolkit/managed.json` identifica os arquivos do
bundle. Ao encontrar edição local conflitante em um deles, o instalador indica
o caminho antes de substituir o workflow.

## Instalação só de MCP

```sh
sh install/install.sh mcp list
sh install/install.sh mcp install --agents codex --servers ast-grep,serena --dry-run --json
sh install/install.sh mcp install --agents codex --servers ast-grep,serena --yes --approve-deps <SHA-256>
sh install/install.sh mcp doctor --agents codex --servers ast-grep,serena
sh install/install.sh mcp uninstall --agents codex --servers ast-grep,serena --yes
```

O escopo padrão é o checkout Git atual (`.codex/config.toml`). Use
`--repo /caminho/do/checkout` ou `--scope user` (`~/.codex/config.toml`). O
plano identifica seleção, escopo, destino, plataforma, origens, hashes e modo
de aquisição. `--dry-run` não escreve, consulta registros nem transfere
arquivos. Revise o plano antes de reaplicar o hash; se o plano mudar, a
aprovação anterior não vale.

- **Automação:** `--yes --approve-deps SHA-256` aprova o plano completo.
  `--yes` sozinho só registra; nunca autoriza aquisição.
- **Terminal interativo:** execute sem essas duas opções, revise o plano e
  digite o hash exato. Enter vazio adia sem gravar configuração nem baixar.
- **Insumos locais:** inclua `--deps-dir /caminho/privado/deps` tanto na
  simulação como na aplicação. Use os arquivos do plano em `deps/<servidor>/` e
  um cache uv compatível em `deps/uv-cache/`. O instalador confere o conteúdo e
  usa uv em modo offline. Para gates, use o digest já disponível no
  armazenamento local do Podman; não há importação automática de tarball nem
  download de bases.

Para os dois MCPs públicos, disponibilize Python 3.13 e uv localmente; o
runtime é isolado no prefixo. O launcher não chama `uvx` para instalar o
servidor. O lock de cada commit vem dentro do arquivo verificado. Extensões ou
servidores de linguagem opcionais da Serena são responsabilidade do operador:
prepare-os antes de usar funções semânticas. O launcher impõe modo offline a
uv/npm, não uma sandbox de rede para ferramentas de terceiros.

Em caso de conflito, preserve a entrada manual. O instalador não a assume como
sua. Uma falha de aquisição não registra novos destinos; arquivos verificados
já preparados podem permanecer no prefixo.

### Gates próprios (opt-in)

Instale antes o toolkit em um prefixo confiável fora do checkout e prepare um
arquivo privado **0600** fora dele. Inclua `image` (referência OCI aprovada por
digest) e os caminhos absolutos `release`, `policy`, `databases` e `artifacts`,
todos independentes. Use um snapshot aprovado e um diretório de artefatos
**0700**. Veja os pré-requisitos de cada gate no [inventário](inventory.md).

```sh
sh install/install.sh mcp install --agents codex --servers py-deploy-sec-mcp \
  --gate-config /caminho/privado/py-gate.json --dry-run
```

Revise e aplique com `--yes --approve-deps SHA-256` para obter **somente** a
imagem do perfil por digest, se ausente. Use `--yes` sem hash apenas quando
quiser registrar sem aquisição. O registro não inicia o scanner. Ao abrir o
servidor, o lançador verifica Podman rootless e o digest já presente, cria um
diretório privado por execução e não faz pull. O `doctor` não prova execução
real; nenhuma opção aprova deploy.
