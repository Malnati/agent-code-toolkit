# Generative UI Standards — A2UI v1.0 & MCP-UI (regra permanente)

Vale para todo agente desta máquina (Orca, Claude Code, Antigravity, Cursor,
OpenCode e GitHub Copilot; Codex mantido apenas em compatibilidade passiva via
`AGENTS.md`, sem dispatch ativo).

## Fonte única de verdade (anti-duplicação)

O contrato técnico completo (árvore de decisão A2UI vs. MCP-UI, exemplos
mínimos de payload, guardrails de segurança, i18n via `react-intl` e tipagem
TypeScript estrita) vive em um único documento canônico:

- `~/GitHub/malnati/genui-kit/docs/agents/GENUI_STANDARDS.md`
- Contratos e catálogo fechado: `~/GitHub/malnati/genui-kit/packages/ui-contracts/`
- Servidor MCP compartilhado (`mcp-genui`): `~/.local/share/mcp-genui/current/.venv/bin/mcp-genui`

Não duplique o conteúdo integral da especificação nos arquivos de configuração
de cada motor; mantenha apenas o ponteiro conciso propagado por
`rules/genui-standards.section.md`.

## Fluxo obrigatório via servidor MCP `mcp-genui`

Antes de concluir qualquer tarefa que gere ou modifique componentes de
interface, formulários gerados a partir de SQL/DDL ou widgets visuais MCP:

1. **Consultar catálogo fechado:** invocar `mcp__mcp-genui__inspect_ui_catalog`
   para obter os 11 componentes permitidos (`Card`, `Column`, `Row`, `Text`,
   `TextField`, `Select`, `Button`, `DataTable`, `Badge`, `Alert`, `Form`) e
   suas restrições de acessibilidade e i18n.
2. **Scaffold (quando partir de DDL PostgreSQL ou entidade):** invocar
   `mcp__mcp-genui__scaffold_a2ui_surface`.
3. **Validar/empacotar antes da entrega:**
   - Para UI nativa React/Single-SPA (**A2UI v1.0**): invocar
     `mcp__mcp-genui__validate_a2ui_payload` e confirmar `valid: true`.
   - Para widget isolado em sandbox (**MCP-UI**): empacotar exclusivamente via
     `mcp__mcp-genui__build_mcp_ui_resource` (`uri: "ui://..."`, CSP com
     hash `sha256-`, ponte `postMessage`, `<iframe sandbox="allow-scripts">`
     sem `allow-same-origin`).

## Allowlist no gate global de comunicação

As quatro ferramentas locais de leitura/validação do servidor `mcp-genui`
estão declaradas em `known_local_read_tools` no arquivo
`snapshots/codex/config/outbound-messaging-policy.json`:

- `mcp__mcp-genui__validate_a2ui_payload`
- `mcp__mcp-genui__scaffold_a2ui_surface`
- `mcp__mcp-genui__build_mcp_ui_resource`
- `mcp__mcp-genui__inspect_ui_catalog`

Regra canônica: repositório `orca-agent-governance`, `rules/genui-standards.md`.
