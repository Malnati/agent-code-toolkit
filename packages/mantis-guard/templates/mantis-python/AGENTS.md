# Diretrizes para Agentes de IA (MANTIS + Vertical Slices)

## Topologia Obrigatoria
- `skills/<kebab-case>/SKILL.md`: skills modulares no padrao Google MANTIS.
- `reference/docs/` e `reference/scripts/`: documentacao e harness de referencia.
- `workspace/kb/`: base de conhecimento em Markdown (`learnings.jsonl` e `.mantis_state.json` ficam no `.gitignore`).
- `src/core/`: infraestrutura base compartilhada.
- `src/modules/<dominio>/`: fatias verticais por dominio, seguindo `_template.py`:
  - Servicos: `*_service.py`
  - Esquemas/Modelos: `*_schema.py`
  - Repositorios: `*_repository.py`
  - Rotas: `*_router.py`
- `tests/<dominio>/test_*.py`: testes unitarios por dominio.

## Invariantes e Validacao Obrigatoria
- Proibido usar `os.path` (use `pathlib.Path`), imports relativos e `from ... import *`.
- Evite reexportacoes massivas em `__init__.py`.
- Prefira os servidores MCP `ast-grep` e `serena` para buscas e edicoes simbolicas.
- Antes de concluir qualquer alteracao, execute:
  `ls-lint && ruff check && basedpyright && ast-grep scan`
