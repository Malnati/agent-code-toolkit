# Similaridade TypeScript

Requer Node.js 22.18+. O pacote fonte e `packages/similarity-typescript/`.

```sh
analyze-similarity --lang ts --target . --output-dir .report/ts-similarity
```

Leia `summary.md` e `high_similarity.md` antes de implementar novos simbolos.
A analise usa a TypeScript Compiler API, AST 3-grams e Jaccard exato.
