# Instalacao (macOS e Ubuntu)

## Codex e Orca em servidor Ubuntu

Em Ubuntu 24.04 ou posterior com systemd, use o deployment `codex-orca`.
Escolha uma conta não root existente. O instalador consulta o cadastro do
sistema para localizar seu diretório pessoal. O prefixo padrão é
`~/.local/agent-code-toolkit` da conta-alvo. Use `--prefix` para atualizar
um prefixo existente em outro subdiretório dessa conta.

```sh
sh install/install.sh install --deployment codex-orca --target-user dev --dry-run
sudo sh install/install.sh install --deployment codex-orca --target-user dev \
  --yes --approve-deps SHA_DO_PLANO
```

O plano mostra destinos, versões, hashes e a operação de serviço. Gere-o
como a conta-alvo ou como root, sem baixar artefatos. `install` e `upgrade`
começam como root para provisionar pacotes do Ubuntu e o gerenciador de
serviços da conta. Os downloads de runtimes, a configuração e o serviço
operam como o usuário-alvo. O instalador reaproveita versões compatíveis do
Codex CLI, Orca Server, Node.js e uv. Para instalações novas, verifica o
SHA-256 em `manifest/sources.lock`. Python 3.13 para os MCPs vem do uv quando
ausente. O mesmo hash vale para `upgrade` se a seleção e os destinos
forem idênticos.

Para habilitar a validação de checkouts, passe `--workspace-root /srv/workspaces`
ao `install` ou `upgrade`. Use o caminho absoluto do diretório que contém
os checkouts como filhos diretos. O plano mostra a raiz selecionada, e a
aplicação confere se a conta-alvo consegue listar e acessar esse diretório.
O prefixo gerenciado guarda a raiz em
`share/agent-code-toolkit/state/workspace-root`. Um upgrade sem a opção
preserva a raiz configurada.

Em instalações novas, a unidade de usuário `orca-serve.service` escuta em
`127.0.0.1`, com linger habilitado para continuar após logout. O deployment
e a instalação direta em Linux usam o mesmo drop-in
`~/.config/systemd/user/orca-serve.service.d/10-agent-code-toolkit.conf`.
A instalação direta só configura uma unidade existente, como usuário não
root. O PATH põe o `bin` do prefixo em primeiro lugar, seguido por
`~/.local/bin`, `~/.npm-global/bin` e pelos diretórios do sistema.
O instalador não edita a unidade principal. Um drop-in legado
`99-agent-code-toolkit-path.conf` no formato gerado pelo toolkit é removido;
se contiver configuração manual, preserve-o e reconcilie o conflito antes de
repetir a operação.

O instalador recarrega a configuração e verifica o ambiente efetivo da unidade
antes de importar `PATH` e `AGENT_CODE_TOOLKIT_PREFIX`. Um daemon já ativo
é reiniciado quando essas variáveis divergem. Um conflito com a configuração
do operador interrompe a aplicação antes do reinício. Se o gerenciador de
usuário estiver indisponível, o deployment exige que ele seja restabelecido.
A instalação direta pode gravar o drop-in com ativação pendente.
`check` e `--dry-run` não alteram o serviço.

Faça login no Codex como o usuário-alvo e use `orca-ide pair` quando quiser
parear um cliente. Em instalações novas com Codex no prefixo, execute
`<prefixo>/bin/codex login` ou inclua esse diretório no `PATH` do terminal
administrativo. O serviço novo já inclui o prefixo no ambiente.

Como o usuário-alvo, confira o estado com um ambiente mínimo:

```sh
PATH="$HOME/.local/agent-code-toolkit/bin:$PATH" \
  "$HOME/.local/agent-code-toolkit/bin/toolkit-doctor"
```

Para aderir um checkout posteriormente, execute como o usuário-alvo:

```sh
sh install/install.sh install --deployment codex-orca --target-user dev \
  --repo /caminho/do/checkout --template python --dry-run
sh install/install.sh install --deployment codex-orca --target-user dev \
  --repo /caminho/do/checkout --template python --yes
```

Use `typescript` para o template TypeScript. O instalador sempre usa `mantis-init`
em modo `adapt-existing`. Preserva a política existente e sincroniza apenas o
bloco MANTIS no `AGENTS.md` raiz, mesmo quando `.ls-lint.yml` já existe.

Serena passa a preferir o BasedPyright do prefixo na descoberta de Python.
A adesão de um checkout Python corrige a seleção ausente, vazia ou dependente
do download padrão do Pyright. As opções locais de Serena ficam em
`~/.serena` e `.serena/`, com a configuração do checkout excluída do Git.

O PreToolUse do perfil mantém as consultas Git e systemd, o diagnóstico
`<prefixo>/bin/toolkit-doctor` sem argumentos e as consultas Orca `status`, `worktree ps`, `agent list`, `repo list`,
`orchestration run-current` e `skills get <id>`, com `--json` opcional.
A versão fixada (1.4.295) usa `orchestration run-current` para a consulta de
estado do Run; ela não oferece `orchestration status`. A consulta deve usar o executável Orca da sessão
(`ORCA_CLI_COMMAND`; na ausência, `orca-ide`). O leitor de tela do GNOME
não é aceito. As instruções geradas mostram o caminho absoluto do
`toolkit-doctor`. No Linux, o hook e o doctor aceitam o lançador gerenciado
em `~/.orca/cli/bin/orca` quando `ORCA_CLI_COMMAND` contém seu caminho
absoluto. Ambos conferem a estrutura do lançador e os arquivos do runtime
em `~/.orca-remote` antes da primeira execução. Copie o caminho literal
informado pelo doctor para fazer as consultas autorizadas.

Para validar um diretório a partir do bot, use o caminho literal do
diagnóstico, inclusive quando `repo list` estiver vazio:

```sh
/home/dev/.local/agent-code-toolkit/bin/toolkit-doctor --workspace Aneety/framey --path docs/team/draft
```

O diagnóstico consulta o remoto GitHub `origin` local de cada checkout sob a raiz
configurada. Ele mostra o slug canônico e, quando só o nome do repositório
coincide em um único checkout, identifica o resultado como candidato. Use o
slug canônico nas próximas consultas. A validação usa a política da raiz Git
e inventaria os arquivos do diretório solicitado em uma área temporária.
O código `0` indica validação concluída, `1` indica infrações e `2` indica
que a validação não pôde ser executada. Se o diretório estiver indisponível,
o diagnóstico informa o slug canônico e o caminho relativo solicitado.
Confira esse caminho dentro do checkout localizado. Se houver infrações, abra uma
sessão no checkout autorizado para corrigir os caminhos indicados e repetir a checagem.

No Linux, as [regras nativas do Codex](https://learn.chatgpt.com/docs/agent-configuration/rules)
são instaladas apenas quando o perfil restrito usa o home dedicado
`CODEX_HOME="$HOME/.codex-mantis"`. Não aponte o perfil padrão para esse
diretório. Homes legados ou compartilhados não recebem o arquivo: nesses
homes, o PreToolUse continua decidindo pelo contexto completo da chamada.
Para preparar o home dedicado sem alterar o serviço Orca, pré-visualize o
renderizador com o prefixo instalado:

```sh
CODEX_HOME="$HOME/.codex-mantis" CODEX_ORCA_PROFILE=1 \
  python3 -B install/render_config.py --engine codex --prefix "<prefixo>" --dry-run
```

Remova `--dry-run` para gravar a configuração no home dedicado. A sessão
restrita precisa usar esse mesmo `CODEX_HOME` e carregar os hooks e os
servidores MCP desse home. O renderizador não muda o serviço nem migra contas.

A busca literal usa `grep -F -- padrão arquivo...` ou
`rg -F -- padrão arquivo...`. Se `RIPGREP_CONFIG_PATH` estiver definido,
use `rg --no-config -F -- padrão arquivo...`. Cada alvo precisa ser um
arquivo regular, com extensão `.md`, `.rst`, `.adoc` ou `.log` tanto no
caminho informado quanto no destino resolvido. Não combine a busca com
outras chamadas, redirecionamentos ou recursão. Testes e alterações Git
continuam no terminal administrativo independente.

Para Codex, um hook restrito existente, a unidade Orca ou o marcador
`~/.config/orca/.ls-lint.yml` também mantêm o modo restrito em instalações e
upgrades comuns. Os hooks serão registrados no `$CODEX_HOME` (por padrão
`~/.codex`). Os comandos existentes no mesmo prefixo e seus registros de
confiança são preservados; revise novos comandos em `/hooks` antes de confiar.
O instalador só acrescenta as chaves de política ausentes no `config.toml`,
nos `*.config.toml` existentes e nas configurações existentes em
`~/.orca/bots/*/.codex/config.toml`. TOML inválido ou chave incompatível
interrompem a instalação antes de escrever essas configurações. Revise
`approval_policy` e `sandbox_mode` separadamente: o instalador não os altera.

O doctor verifica o registro, a resposta de cada MCP e a confiança dos hooks
gerenciados no Codex. Ele informa a seleção da CLI, a confirmação da sua
versão, o estado da unidade systemd e a origem do processo ativo. Aplique
o instalador em um terminal administrativo via SSH.
Ele habilita e inicia a unidade padrão de loopback quando precisa criá-la,
preserva os arquivos do operador e informa conflitos no ambiente efetivo.

No checkout do toolkit registrado como workspace do Orca, execute
`python3 tests/validate_codex_orca.py` pelo terminal administrativo. O teste
abre um chat novo e requer evidência no registro Codex de que a tentativa
de busca estrutural pelo shell foi bloqueada antes da execução. Consulte
`/hooks` e `/mcp` na sessão nova para diagnóstico. Valide `apply_patch` com
arquivos descartáveis no checkout, em `~/.codex` e em `~/.config/orca`.
Consulte [Integração com agentes](agents.md) para o escopo.

<a name="w1-proveniencia-e-pareamento"></a>

## Proveniência e pareamento — cliente Orca local ↔ host Orca (W1)

No W1, o pareamento liga o cliente Orca local ao serviço Orca de um host.
Esta worktree é referência do `agent-code-toolkit`, não fonte do host
pareado. Use o [registro de proveniência W1](w1-orca-intake.md), sem inferir
a origem do host a partir da versão do cliente ou do checkout do toolkit.

Distinga quatro elementos:

1. **Remoto canônico:** repositório autorizado a gerar o build do host.
2. **SHA do commit-fonte:** revisão usada no build. Uma tag ou release com
   link deve permitir conferir qual é esse commit.
3. **ID/digest instalado:** identidade imutável do artefato em uso no host
   pareado, não seu número de versão.
4. **Registro auditável:** evidência que liga esse mesmo ID/digest instalado
   ao remoto canônico e ao SHA do commit-fonte.

### Checklist W1

- [ ] Identificar o host por referência opaca e registrar o instante em UTC.
- [ ] Registrar o tipo e o ID/digest do artefato instalado, o método de coleta,
      a versão reportada pelo host e como foi obtida.
- [ ] Conferir a URL do repositório autorizado, a revisão e a correspondência
      do ID/digest instalado com a evidência de origem. Marcar
      `nao_verificavel` se faltar um elo ou se houver divergência.
- [ ] Separar a proveniência do aceite operacional. Para validar o fluxo no
      Orca pareado, identificar evidência distinta de sessão nova, retomada
      de sessão, anexo associado ao envio, handoff entregue ao destinatário
      técnico e callback correlacionado com a operação de origem. Uma prova
      de uma superfície não comprova as demais.

### Resposta-modelo técnica para tickets

- **A — Artefato instalado:** tipo, ID/digest e método de coleta no host
  pareado; versão reportada e como foi obtida.
- **B — Proveniência:** repositório canônico e revisão; link de CI, release,
  atestado, manifesto ou registro de instalação que vincule o mesmo ID/digest
  de A à fonte e à revisão.
- **C — Se não verificável:** `nao_verificavel`, motivo, identificador opaco
  do host e responsável pelo repositório do host para homologação. Marcar
  dados ausentes como `não definido`. Não incluir segredos.

## Instalação portátil

Requer Python 3.12+, Node.js 22.18+, npm, uv, curl, tar e unzip.
Use um prefixo de usuario, sem sudo.

```sh
sh install/install.sh check --profile minimal
sh install/install.sh install --profile minimal --yes
sh install/install.sh install --profile full --agents claude,codex --yes
sh install/install.sh doctor
```

Minimal instala analisadores, MANTIS, ls-lint, ast-grep, ruff e basedpyright.
Full tambem registra os MCPs publicos ast-grep e serena. Nenhum servico de
memoria ou componente privado e instalado. Configure MCPs opcionais no arquivo
nativo do agente, fora dos blocos gerenciados pelo toolkit.

Opcoes: `--prefix DIR`, `--profile minimal|full`, `--agents LISTA`, `--dry-run`,
`--yes`. `PREFIX`, `PROFILE` e `AGENTS` fornecem defaults equivalentes.
Reinicie o agente depois de instalar para carregar hooks e MCPs.

```sh
sh install/install.sh install --profile full --dry-run --yes
sh install/install.sh install --profile full --prefix "$HOME/.agent-toolkit" --yes
sh install/install.sh uninstall --yes
```

O guard MANTIS requer `.ls-lint.yml` no repositorio. Prettier/ESLint sao exigidos
apenas quando o projeto declara a configuracao correspondente. JSON invalido
falha fechado: corrija manualmente e repita. A branch `fix/codex-first-install`
preserva hooks externos e configuracoes Codex fora das entradas gerenciadas.

A desinstalacao remove arquivos e entradas gerenciados pelo toolkit. Ferramentas
externas pinadas permanecem no prefixo para preservar outros usos. Backups e
dados externos nao sao removidos.

Valide scripts POSIX com `sh .github/scripts/lint-shell.sh`. O linter usa
`shellcheck -s sh` nos `.sh` versionados e nos lançadores de shell de
`bin/` e dos pacotes, inclusive quando o caminho contém espaços ou quebras
de linha. Execute `sh tests/run.sh` para os testes offline; a validação de
sessão `tests/validate_codex_orca.py` continua separada.

## Instalação só de MCP

```sh
sh install/install.sh mcp list
sh install/install.sh mcp install --agents cursor,claude --servers ast-grep,serena --dry-run --json
sh install/install.sh mcp install --agents cursor,claude --servers ast-grep,serena --yes --approve-deps <SHA-256>
sh install/install.sh mcp doctor --agents cursor,claude --servers ast-grep,serena
sh install/install.sh mcp uninstall --agents cursor,claude --servers ast-grep,serena --yes
```

O escopo padrão é o checkout Git atual. Use `--repo /caminho/do/checkout` ou
`--scope user`. O plano identifica seleção, escopo, destino, plataforma,
origens, hashes e modo de aquisição. `--dry-run` não escreve, consulta
registros nem transfere arquivos. Revise o plano antes de reaplicar o hash;
se o plano mudar, a aprovação anterior não vale.

- **Automação:** `--yes --approve-deps SHA-256` aprova o plano completo.
  `--yes` sozinho só registra; nunca autoriza aquisição.
- **Terminal interativo:** execute sem essas duas opções, revise o plano e
  digite o hash exato. Enter vazio adia sem gravar configuração nem baixar.
- **Insumos locais:** inclua `--deps-dir /caminho/privado/deps` tanto na
  simulação como na aplicação. Use os arquivos do plano em
  `deps/<servidor>/` e um cache uv compatível em `deps/uv-cache/`. O
  instalador confere o conteúdo e usa uv em modo offline. Para gates use o
  digest já disponível no armazenamento local do Podman; não há importação
  automática de tarball nem download de bases.

Para os dois MCPs públicos, disponibilize Python 3.13 e uv localmente; o
runtime é isolado no prefixo. O launcher não chama `uvx` para instalar o
servidor. O lock de cada commit vem dentro do arquivo verificado. Extensões
ou servidores de linguagem opcionais da Serena são responsabilidade do
operador: prepare-os antes de usar funções semânticas. O launcher impõe modo
offline a uv/npm, não uma sandbox de rede para ferramentas de terceiros.

Em caso de conflito, preserve a entrada manual. O instalador não a assume como
sua. O perfil legado `full` registra os lançadores sem preparar os MCPs; depois
gere e aplique o plano `mcp install --scope user` para preparar só as
dependências. Se a configuração anterior não pertencer ao instalador MCP,
ela pode ser mantida e migrada separadamente. Uma falha de aquisição não
registra novos destinos; arquivos verificados já preparados podem permanecer
no prefixo.

### Gates próprios (opt-in)

Instale antes o toolkit em um prefixo confiável fora do checkout e prepare um
arquivo privado **0600** fora dele. Inclua `image` (referência OCI aprovada por
digest) e os caminhos absolutos `release`, `policy`, `databases` e `artifacts`,
todos independentes. Use um snapshot aprovado e um diretório de artefatos
**0700**. Veja os pré-requisitos de cada gate no [inventário](inventory.md).

```sh
sh install/install.sh mcp install --agents cursor --servers py-deploy-sec-mcp \
  --gate-config /caminho/privado/py-gate.json --dry-run
```

Revise e aplique com `--yes --approve-deps SHA-256` para obter **somente** a
imagem do perfil por digest, se ausente. Use `--yes` sem hash apenas quando
quiser registrar sem aquisição. O registro não inicia o scanner. Ao abrir o
servidor, o lançador verifica Podman rootless e o digest já presente, cria
um diretório privado por execução e não faz pull. O `doctor` não prova
execução real; nenhuma opção aprova deploy.
