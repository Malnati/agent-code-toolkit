# Mapa das origens no sistema de arquivos

Inventario levantado na maquina de referencia (macOS arm64) antes do snapshot.
Nada desta secao e copiado automaticamente; serve para rastrear de onde cada
capacidade veio e para onde ir quando a origem mudar.

## Similaridade estrutural

| Caminho local | Papel | Destino no toolkit |
| --- | --- | --- |
| `~/GitHub/malnati/orca-agent-governance/tools/ast-similarity/` | pacote Python (Tree-sitter) | `packages/similarity-python/` |
| `~/GitHub/malnati/orca-agent-governance/tools/ts-ast-similarity/` | pacote TypeScript (Compiler API) | `packages/similarity-typescript/` |
| `~/GitHub/malnati/orca-agent-governance/scripts/analyze_similarity.py` | launcher que escolhe `--lang py|ts` | `bin/analyze-similarity` |
| `~/bin/ast-similarity`, `~/.local/bin/ast-similarity` | atalhos de runtime | `bin/ast-similarity` |
| `~/bin/ts-ast-similarity`, `~/.local/bin/ts-ast-similarity` | atalhos de runtime | `bin/ts-ast-similarity` |
| `orca-agent-governance/rules/structural-similarity-analysis.md` | regra canonica | `packages/agent-rules/` |
| `orca-agent-governance/rules/ts-ast-similarity.md` | regra canonica TS | `packages/agent-rules/` |

## Nomes, lint e formato (MANTIS)

| Caminho local | Papel | Destino no toolkit |
| --- | --- | --- |
| `orca-agent-governance/hooks/mantis_repo_guard.py` | guard fail-closed | `packages/mantis-guard/hook/` |
| `orca-agent-governance/scripts/mantis_init_repo.py` | scaffolder | `packages/mantis-guard/scripts/` |
| `orca-agent-governance/templates/mantis-python/` | template Python | `packages/mantis-guard/templates/mantis-python/` |
| `orca-agent-governance/.ls-lint.yml` | regra base de nomes | `packages/config-base/.ls-lint.yml` |
| `orca-agent-governance/pyproject.toml` | ruff/basedpyright/pytest | `packages/config-base/pyproject.toml` |
| `orca-agent-governance/rules/ast-grep-mcp-mandatory.md` | regra de busca estrutural | `packages/agent-rules/` |

O template TypeScript (`templates/mantis-typescript/`) foi criado neste
repositorio para fechar a lacuna de guardrail TS: `ls-lint` + ESLint flat config
+ Prettier + `tsconfig` estrito + ast-grep.

## Memoria entre sessoes

| Caminho local | Papel | Tratamento |
| --- | --- | --- |
| `~/.local/lib/ai-memory/` | bundle instalado 3.6.5 | pin + `uv tool install` |
| `~/.local/bin/ai-memory` | binario | instalado no prefixo |
| `~/.claude/settings.json` | hooks Claude | `ai-memory install-hooks` |
| `~/.codex/hooks.json` | hooks Codex | `ai-memory install-hooks` |
| `~/.cursor/hooks.json` | hooks Cursor | `ai-memory install-hooks` |
| `~/.config/opencode/opencode.json` + plugins | hooks OpenCode | `ai-memory install-hooks` |
| `~/.copilot/hooks/ai-memory.json` | hooks Copilot | `ai-memory install-hooks` |
| `~/.gemini/settings.json` | hooks Gemini | `ai-memory install-hooks` |
| `~/Library/LaunchAgents/com.github.akitaonrails.ai-memory.plist` | servico macOS | recriado como LaunchAgent do toolkit |
| `~/Library/Application Support/ai-memory/` | **dados reais** (wiki, DB, sessoes) | **nunca copiado** |

## MCP estrutural

| Caminho local | Papel | Tratamento |
| --- | --- | --- |
| `~/.local/share/ast-grep-mcp/51d5a23f...` | runtime pinado | pin por commit; sem copia |
| `~/Library/.../ast-grep` (Homebrew) | binario `ast-grep` 0.51.3 | download pinado |
| `~/.local/share/serena-mcp/current/` | runtime serena | pin por commit; sem copia |
| `~/GitHub/malnati/genui-kit/` | fonte genui (`ed07eb4`) | pin; sem copia |
| `~/.local/share/mcp-genui/current/` | runtime genui (`bb6c16f`) | registrado se existir |
| `~/.gemini/config/plugins/mantis-guard/` | plugin Gemini existente | recriado pelo instalador |
| `~/.copilot/hooks/mantis-guard.json` | hook Copilot existente | recriado pelo instalador |

## Configuracoes por motor (schema observado)

| Motor | Hooks | MCP |
| --- | --- | --- |
| Claude | `hooks.PreToolUse[]/PostToolUse[]` com grupos `{matcher, hooks[]}` | `~/.claude.json` → `mcpServers` |
| Codex | `hooks.<Evento>[]` com `{matcher, hooks[{type,command,statusMessage,timeout}]}` | `~/.codex/config.toml` → `[mcp_servers.<nome>]` |
| Cursor | `hooks.preToolUse[]/postToolUse[]` com `{command,timeout,failClosed}` | `~/.cursor/mcp.json` |
| Copilot | `version:1`, `hooks.PreToolUse[].bash`, `timeoutSec` | `~/.copilot/mcp-config.json` |
| Gemini | plugin nomeado em `~/.gemini/config/plugins/mantis-guard/hooks.json` | `~/.gemini/settings.json` → `mcpServers` |
| OpenCode | plugin JS via `opencode.json` → `plugin` | `opencode.json` → `mcp` ou `mcp.servers` |

## Nunca copiados

`~/Library/Application Support/ai-memory/**`, `~/.local/share/ai-memory/**`,
`.env`, tokens, chaves, bancos SQLite, sessoes, logs, caches, backups,
`.venv`, `node_modules`, `.report`, `__pycache__`, estado de runtime,
`~/.codex/state/**`, `~/.copilot/session-state/**`.
