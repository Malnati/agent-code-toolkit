## Análise de Duplicidade Estrutural (regra permanente)

Ao auditar ou refatorar repositórios Python (`.py`) ou TypeScript (`.ts`, `.tsx`),
execute `ast-similarity` antes de criar novas funções, métodos ou classes:
`uv run --project "$HOME/GitHub/malnati/orca-agent-governance/tools/ast-similarity" ast-similarity --target "<repo_destino>" --output-dir "<repo_destino>/.report/similarity"`
(atalho equivalente: `~/bin/ast-similarity --target "<repo_destino>" --output-dir "<repo_destino>/.report/similarity"`).
Leia em ordem para preservar contexto: `summary.md`, `high_similarity.md` (85%–100%),
e sob demanda `medium_similarity.md` (60%–84.9%) e `full_report.json`.
Consulte `summary.md` e `high_similarity.md` para consolidar duplicidades antes de adicionar símbolos; mantenha `.report/` no `.gitignore`.
Canônica: `orca-agent-governance`, `rules/structural-similarity-analysis.md`.
