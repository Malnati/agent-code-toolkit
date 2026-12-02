# Integracao por motor

Todos os motores recebem o guard MANTIS e o bloco de regras. O perfil `full`
adiciona MCP `ast-grep`, `serena` e `mcp-genui`. O perfil `memory` delega hooks e
MCP de memoria ao proprio `ai-memory`, que conhece o schema de cada motor.

| Motor | Hooks MANTIS | Arquivo de regras | MCP |
| --- | --- | --- | --- |
| Claude Code | `~/.claude/settings.json` (`PreToolUse`/`PostToolUse`) | `~/.claude/CLAUDE.md` | `~/.claude.json` (`mcpServers`) |
| Codex CLI | `~/.codex/hooks.json` (grupos aninhados) | `~/.codex/AGENTS.md` | `~/.codex/config.toml` (`[mcp_servers.*]`) |
| OpenCode | plugin `~/.config/opencode/plugins/` via `opencode.json` | `~/.config/opencode/AGENTS.md` | `opencode.json` (`mcp` ou `mcp.servers`) |
| Cursor | `~/.cursor/hooks.json` (`preToolUse`/`postToolUse`) | `~/.cursor/rules/agent-code-toolkit.mdc` | `~/.cursor/mcp.json` |
| Copilot CLI | `~/.copilot/hooks/mantis-guard.json` | `~/.copilot/copilot-instructions.md` | `~/.copilot/mcp-config.json` |
| Gemini CLI / Antigravity | `~/.gemini/config/plugins/mantis-guard/` | `~/.gemini/GEMINI.md` | `~/.gemini/settings.json` |

## Comandos registrados

O guard e sempre invocado pelo caminho absoluto do prefixo, com `python3 -B` e
o formato de saida do motor:

| Motor | Comando |
| --- | --- |
| Claude | `python3 -B <prefix>/bin/mantis-guard --phase pre` |
| Codex | `... --phase pre --format codex` |
| Cursor | `... --phase pre --format cursor` |
| Copilot | `... --phase pre --format copilot` |
| Gemini | `... --phase pre` |
| OpenCode | plugin JS executa `... --phase pre` e lanca erro se o guard retornar 2 |

Formatos de saida: `stderr` (Claude, Gemini), `codex`, `cursor` (JSON com
`permission: deny`), `copilot`. O guard retorna `0` para permitido e `2` para
bloqueio fail-closed, sempre terminando com `Proximo passo:`.

## Idempotencia

- Entradas gerenciadas contem o caminho do prefixo e sao removidas antes de
  serem recriadas; executar `install` duas vezes nao duplica hooks.
- Blocos Markdown usam `<!-- BEGIN agent-code-toolkit -->` /
  `<!-- END agent-code-toolkit -->`; existe no maximo um bloco por arquivo.
- Codex TOML usa `# BEGIN agent-code-toolkit` / `# END agent-code-toolkit` e
  recusa duplicar tabela `[mcp_servers.*]` que ja exista fora do bloco.
- Cada arquivo alterado ganha backup `*.bak.<timestamp>` antes da escrita.

## Ai-memory

No perfil `memory`, o instalador chama o proprio ai-memory:

```sh
ai-memory install-hooks --agent claude-code --apply --server-url http://127.0.0.1:49375
ai-memory install-mcp  --client claude-code --apply --server-url http://127.0.0.1:49375
```

Mapeamento: `claude`→`claude-code`, `codex`→`codex`, `opencode`→`open-code`,
`cursor`→`cursor`, `copilot`→`copilot-cli` (hooks) e `copilot` (MCP),
`gemini`→`gemini-cli` + `antigravity-cli`.

Isso evita replicar schemas proprietarios e mantem o comportamento oficial de
captura, handoff e MCP.

## OpenCode

O plugin e gerado em
`<prefix>/share/agent-code-toolkit/opencode/mantis-guard-plugin.js` e registrado
em `plugin` como `file://...`. Ele executa o guard antes de ferramentas de
escrita/shell e converte bloqueio em erro visivel para o agente.

## Remocao

`install/install.sh uninstall` remove as entradas gerenciadas de cada motor
selecionado. Backups permanecem no disco para auditoria.
