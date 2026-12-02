## Padrões de Generative UI — A2UI v1.0 e MCP-UI (regra permanente)

Para UI React/Single-SPA, formulários de DDL PostgreSQL ou widgets MCP visuais, siga `~/GitHub/malnati/genui-kit/docs/agents/GENUI_STANDARDS.md` (fonte única, sem duplicar).
Antes de concluir, use `mcp-genui`: `inspect_ui_catalog`, `scaffold_a2ui_surface` (DDL/entidade), `validate_a2ui_payload` (A2UI) e `build_mcp_ui_resource` (MCP-UI).
Proibido `dangerouslySetInnerHTML` em A2UI e `allow-same-origin` com `allow-scripts` em MCP-UI; i18n via `react-intl` (`*.messages.ts`), identificadores em inglês. Canônica: `orca-agent-governance`, `rules/genui-standards.md`.
