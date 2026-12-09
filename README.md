# agent-code-toolkit

Toolkit aberto e portavel para maquinas que rodam agentes de codigo. Empacota
quatro capacidades que antes viviam espalhadas em `~/.codex`, `~/.claude`,
`~/.cursor`, `~/.config/opencode`, `~/.gemini`, `~/.copilot`, `~/.local` e
`~/bin`:

1. **Similaridade estrutural** — analisadores deterministas de AST para Python
   (Tree-sitter) e TypeScript/TSX (Compiler API), com relatorios de duplicidade.
2. **MANTIS** — guardrail fail-closed de nomes, lint e formato para Python e
   TypeScript, com templates de repositorio e inicializador.
3. **MCP estrutural** — `ast-grep` e `serena` registrados por motor.
4. **Segurança Python offline** — MCP stdio para SAST, detecção de segredos e auditoria de dependências com banco local.

Este repositorio e a fonte dos componentes proprios, publicados sob [MIT](LICENSE).
Dependencias externas conservam suas licencas; veja [avisos de terceiros](THIRD_PARTY_NOTICES.md).
A instalacao e o inventario funcionam sem outros clones.

## Instalacao rapida

Pre-requisitos: Python 3.12+, Node.js 22.18+, npm, `curl`, `tar`, `unzip` e
[uv](https://docs.astral.sh/uv/). Sem `sudo`.

```sh
git clone https://github.com/Malnati/agent-code-toolkit.git
cd agent-code-toolkit
sh install/install.sh check --profile minimal
sh install/install.sh install --profile full --agents claude,codex,opencode,cursor,copilot,antigravity --yes
sh install/install.sh doctor
sh install/install.sh mcp list
```

Perfis:

| Perfil | Conteudo |
| --- | --- |
| `minimal` | Similaridade Python/TS, MANTIS Python/TS, `ls-lint`, `ast-grep`, `ruff`, `basedpyright` |
| `full` | `minimal` + MCP `ast-grep` e `serena` |

Comandos: `check`, `install`, `doctor`, `upgrade`, `uninstall`. Opcoes
principais: `--prefix`, `--profile`, `--agents`, `--dry-run`, `--yes`.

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
              agent-rules/, config-base/, mcp-python-security/
  share/agent-code-toolkit/
              manifest/, install/, scripts/, state/
```

Configuracao por motor: hooks MANTIS, bloco de regras e (perfil `full`) MCP.
Ver [docs/agents.md](docs/agents.md).

Veja [entradas, saídas e produtos dos 18 recursos próprios](docs/inventory.md#inventário-funcional-de-mcp)
e [como registrar apenas os MCPs escolhidos](docs/install.md#instalação-só-de-mcp).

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
- [Verificação offline de releases via MCP](docs/deploy-sec-mcp.md)
- [Instalacao macOS/Ubuntu](docs/install.md)
- [Integracao por motor](docs/agents.md)
- [Entrega do perfil gerenciado Codex/Orca](docs/toolkit-runbook.md)
- [Inventario e drift](docs/inventory.md)
- [Pins e atualizacao](docs/pinning.md)
- [Fontes dos componentes](docs/sources.md)

## Validacao

```sh
sh tests/run.sh
sh install/verify.sh
```

CI roda a mesma bateria em `ubuntu-latest` e `macos-latest`, com similaridade
Python habilitada (`RUN_SIMILARITY=1`).

## Gate offline de releases TypeScript

[Servidor MCP dedicado e integração com CI](docs/ts-deploy-sec-mcp.md):
triagem por stdio, scanners em Podman isolado e decisão de promoção separada.

## Segurança Python offline

Use `scan_python_snippet` antes de gravar Python e `scan_python_file` após editar.
A CI e o hook local usam `sh scripts/check-python-security.sh`. Consulte a
[preparação e o registro do MCP](docs/python-security.md).
