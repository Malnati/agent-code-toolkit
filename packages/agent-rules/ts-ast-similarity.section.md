## Análise de Duplicidade Estrutural TypeScript (regra permanente)

Ao auditar, revisar ou refatorar repositório destino com TypeScript (`.ts`, `.tsx`), execute
antes de implementar novas funções, hooks, serviços ou classes:
`node "$HOME/bin/ts-ast-similarity/src/cli.ts" --target "<repo_destino>" --output-dir "<repo_destino>/.report/ts-similarity"`
(determinístico: TypeScript Compiler API + AST 3-grams + Jaccard exato, sem IA; requer Node.js 22.18+, sem build).
Leia em ordem para preservar contexto: `summary.md`, `high_similarity.md` (85%–100%), e sob demanda
`medium_similarity.md` e `full_report.json`; em alvo grande a lista detalhada é truncada em `--max-pairs`,
com a contagem total exata preservada no resumo.
Alvo sem `.ts`/`.tsx` grava os quatro artefatos e sai com `0`; não é erro. Mantenha `.report/` no `.gitignore`.
Para Python use `ast-similarity`. Canônica: `orca-agent-governance`, `rules/ts-ast-similarity.md`.
