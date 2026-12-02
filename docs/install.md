# Instalacao (macOS e Ubuntu)

## Pre-requisitos

| Dependencia | Minimo | macOS | Ubuntu |
| --- | --- | --- | --- |
| Python | 3.12 | `brew install python@3.12` | `sudo apt-get install python3` (24.04+) |
| Node.js | 22.18 | `brew install node` | `nvm install 22.18` ou NodeSource |
| npm | vem com Node | — | — |
| uv | 0.6 | `brew install uv` | `curl -LsSf https://astral.sh/uv/install.sh \| sh` |
| curl/tar/unzip | basicos | pre-instalados | `sudo apt-get install curl tar unzip` |

Nao use `sudo` para o toolkit. Ele instala somente em `~/.local` (ou no
`--prefix` indicado).

## Fluxo recomendado

```sh
sh install/install.sh check --profile memory
sh install/install.sh install --profile memory --yes
sh install/install.sh doctor
```

Reinicie os agentes depois da instalacao para carregar hooks, regras e MCP.

## Perfis

### `minimal`

Instala analisadores, guard MANTIS, templates, `ls-lint`, `ast-grep`, `ruff` e
`basedpyright`; configura MANTIS e regras nos seis motores. Nao instala
`ai-memory` nem servidores MCP adicionais.

### `memory`

Tudo de `minimal` mais `ai-memory` 3.6.5:

- `uv tool install ai-memory==3.6.5` no prefixo;
- `ai-memory install-hooks --agent <motor> --apply` por motor selecionado;
- `ai-memory install-mcp --client <motor> --apply` por motor selecionado;
- `install-hooks --agent antigravity-cli` quando `gemini` esta selecionado;
- servico de usuario: LaunchAgent no macOS, `systemd --user` no Ubuntu.

### `full`

Tudo de `memory` mais registro MCP de `ast-grep`, `serena` e `mcp-genui`
(este ultimo so quando o binario e encontrado em
`~/.local/share/mcp-genui/current` ou em `GENUI_MCP_BIN`).

## Opcoes uteis

```sh
# simular sem escrever
sh install/install.sh install --profile full --dry-run --yes

# somente dois motores e porta alternativa
sh install/install.sh install --profile memory --agents claude,codex --port 49400

# sem servico (ex.: container sem systemd/launchd)
sh install/install.sh install --profile memory --no-service

# sem ligar hooks do ai-memory (apenas binario + MANTIS)
sh install/install.sh install --profile memory --no-memory-hooks

# prefixo dedicado
sh install/install.sh install --profile full --prefix "$HOME/.agent-toolkit"
```

## Variaveis de ambiente

| Variavel | Efeito |
| --- | --- |
| `GENUI_MCP_BIN` | Caminho do binario `mcp-genui` a registrar |
| `GENUI_CONTRACTS_DIR` | Diretorio de contratos do genui |
| `PREFIX` / `PROFILE` / `AGENTS` / `PORT` | Defaults das opcoes equivalentes |

## Servico do ai-memory

macOS: `~/Library/LaunchAgents/com.malnati.agent-code-toolkit.ai-memory.plist`,
escuta em `127.0.0.1:49375`. Logs em
`~/Library/Logs/agent-code-toolkit/`.

Ubuntu: `~/.config/systemd/user/agent-code-toolkit-ai-memory.service`.

Comandos uteis:

```sh
# macOS
launchctl print "gui/$(id -u)/com.malnati.agent-code-toolkit.ai-memory"

# Ubuntu
systemctl --user status agent-code-toolkit-ai-memory
```

## Desinstalacao

```sh
sh install/install.sh uninstall --yes --agents claude,codex,opencode,cursor,copilot,gemini
```

Remove hooks/regras/MCP gerenciados, binarios do toolkit, `lib` e `share` do
toolkit. **Nao** remove `~/Library/Application Support/ai-memory` (macOS) nem
`~/.local/share/ai-memory` (Ubuntu); esses diretorios contem a memoria real do
usuario. Ferramentas externas pinadas (`ls-lint`, `ast-grep`, `ruff`,
`basedpyright`, `ai-memory`) tambem permanecem no prefixo, porque o prefixo pode
ser compartilhado com outros usos e a remocao cega causaria dano collateral.

## Problemas comuns

- `check` falha em Node < 22.18: o analisador TS usa type stripping nativo.
- `ai-memory` nao encontrado: confirme que `~/.local/bin` esta no `PATH`.
- Hook MANTIS nao dispara: o repositorio precisa de `.ls-lint.yml` na raiz.
- `prettier`/`eslint` ausentes: o guard so exige quando o projeto declara a
  configuracao correspondente; instale como devDependency do projeto.
- Configuracao JSON invalida: o instalador falha fechado e preserva o arquivo;
  corrija manualmente e repita.
