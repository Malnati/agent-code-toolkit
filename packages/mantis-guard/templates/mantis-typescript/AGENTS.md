# Diretrizes para Agentes de IA (MANTIS TypeScript + Vertical Slices)

## Topologia Obrigatoria

- `skills/<kebab-case>/SKILL.md`: skills modulares.
- `src/modules/<dominio>/`: fatias verticais por dominio, seguindo `_template.ts`:
  - Servicos: `*_service.ts`
  - Esquemas/Modelos: `*_schema.ts`
  - Repositorios: `*_repository.ts`
  - Rotas: `*_router.ts`
- `tests/<dominio>/test_*.ts`: testes unitarios por dominio.

## Invariantes e Validacao Obrigatoria

- Tipagem estrita (`strict: true`), sem `any` implicito nem `as any` injustificado.
- Validacao explicita nas fronteiras externas (HTTP, env, payloads) com schemas tipados.
- Prefira os servidores MCP `ast-grep` e `serena` para buscas e edicoes simbolicas.
- Antes de concluir qualquer alteracao, execute:
  `ls-lint && npx prettier --check . && npx eslint . && ast-grep scan`
