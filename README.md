# agent-code-toolkit

Toolkit privado e portavel para maquinas que rodam agentes de codigo. Empacota
quatro capacidades que antes viviam espalhadas em `~/.codex`, `~/.claude`,
`~/.cursor`, `~/.config/opencode`, `~/.gemini`, `~/.copilot`, `~/.local` e
`~/bin`:

1. **Similaridade estrutural** — analisadores deterministas de AST para Python
   (Tree-sitter) e TypeScript/TSX (Compiler API), com relatorios de duplicidade.
2. **MANTIS** — guardrail fail-closed de nomes, lint e formato para Python e
   TypeScript, com templates de repositorio e inicializador.
3. **Memoria entre sessoes** — `ai-memory` 3.6.5 com hooks, MCP e servico de
   usuario por motor de agente.
4. **MCP estrutural** — `ast-grep`, `serena` e `mcp-genui` registrados por motor.

O repositorio e um **snapshot distributivel**; as origens canonicas continuam
nos repositorios de governanca. Nenhum segredo, sessao, banco, log, cache,
`.env` ou estado de runtime e copiado.

## Instalacao rapida

Pre-requisitos: Python 3.12+, Node.js 22.18+, npm, `curl`, `tar`, `unzip` e
[uv](https://docs.astral.sh/uv/). Sem `sudo`.

```sh
git clone git@github.com:Malnati/agent-code-toolkit.git
cd agent-code-toolkit
sh install/install.sh check --profile minimal
sh install/install.sh install --profile memory --agents claude,codex,opencode,cursor,copilot,gemini
sh install/install.sh doctor
```

Perfis:

| Perfil | Conteudo |
| --- | --- |
| `minimal` | Similaridade Python/TS, MANTIS Python/TS, `ls-lint`, `ast-grep`, `ruff`, `basedpyright` |
| `memory` | `minimal` + `ai-memory` com hooks/MCP por agente + servico de usuario |
| `full` | `memory` + MCP `ast-grep`, `serena` e `mcp-genui` quando disponivel |

Comandos: `check`, `install`, `doctor`, `upgrade`, `uninstall`. Opcoes
principais: `--prefix`, `--profile`, `--agents`, `--port`, `--dry-run`,
`--yes`, `--no-service`, `--no-memory-hooks`.

## Uso diario

```sh
# duplicidade estrutural
analyze-similarity --target . --output-dir .report/similarity
analyze-similarity --lang ts --target . --output-dir .report/ts-similarity

# scaffolding MANTIS
mantis-init . --template python
mantis-init . --template typescript

# bateria de validacao do repositorio atual
code-check .
```

`analyze-similarity` resolve os pacotes no layout de repositorio
(`<repo>/packages`) ou no layout instalado (`<prefix>/lib/agent-code-toolkit`).

## O que e instalado

```
~/.local/
  bin/        analyze-similarity, ast-similarity, ts-ast-similarity,
              mantis-init, mantis-guard, code-check, ls-lint, ast-grep, ruff...
  lib/agent-code-toolkit/
              similarity-python/, similarity-typescript/, mantis-guard/,
              agent-rules/, config-base/
  share/agent-code-toolkit/
              manifest/, install/, scripts/, state/
```

Configuracao por motor: hooks MANTIS, bloco de regras e (perfil `full`) MCP.
Ver [docs/agents.md](docs/agents.md).

## Garantias

- Sem `sudo`; prefixo padrao `~/.local`.
- Escrita idempotente com marcadores e backup datado de cada arquivo alterado.
- JSON invalido falha fechado; nada e sobrescrito silenciosamente.
- Downloads externos sao pinados e verificados por SHA-256.
- `doctor` compara hashes da instalacao e avisa sobre drift da origem canonica
  sem bloquear.
- O guard MANTIS so age em repositorios opt-in com `.ls-lint.yml`.

## Documentacao

- [Arquitetura e fluxo](docs/architecture.md)
- [Instalacao macOS/Ubuntu](docs/install.md)
- [Integracao por motor](docs/agents.md)
- [Inventario e drift](docs/inventory.md)
- [Pins e atualizacao](docs/pinning.md)
- [Mapa das origens no sistema de arquivos](docs/sources.md)

## Validacao

```sh
sh tests/run.sh
sh install/verify.sh
```

CI roda a mesma bateria em `ubuntu-latest` e `macos-latest`, com similaridade
Python habilitada (`RUN_SIMILARITY=1`).
