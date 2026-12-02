# ast-similarity

Analisador estático determinístico (sem IA/LLM) de similaridade estrutural para código-fonte **Python** (`.py`) e **TypeScript** (`.ts`, `.tsx`), baseado em **Tree-sitter**, canonicalização de AST, AST 3-grams e índice de Jaccard exato.

## Instalação e Execução

Execute diretamente com `uv` a partir de qualquer repositório destino:

```bash
uv run --project /Users/mal/GitHub/malnati/orca-agent-governance/tools/ast-similarity \
  ast-similarity \
  --target /caminho/do/repo_destino \
  --output-dir /caminho/do/repo_destino/.report/similarity
```

Ou usando o wrapper global instalado em `~/bin/ast-similarity`:

```bash
~/bin/ast-similarity \
  --target /caminho/do/repo_destino \
  --output-dir /caminho/do/repo_destino/.report/similarity
```

## Opções da CLI

| Opção | Padrão | Descrição |
| :--- | :--- | :--- |
| `--target` | *(obrigatório)* | Diretório do repositório/projeto a analisar |
| `--output-dir` | `<target>/.report/similarity` | Diretório de saída para os artefatos particionados |
| `--threshold` | `60.0` | Percentual mínimo de similaridade (0.0 a 100.0) |
| `--min-nodes` | `15` | Quantidade mínima de nós na AST para considerar uma entidade |
| `--k` | `3` | Tamanho dos AST k-grams estruturais |
| `--exclude` | *(repetível)* | Diretórios adicionais a ignorar além dos padrões |
| `--include-nested` | `false` | Inclui comparações entre entidade pai e entidade aninhada no mesmo arquivo |
| `--json-summary` | `false` | Emite resumo numérico em JSON no stdout |

## Estrutura de Saída (`.report/similarity/`)

- `summary.md`: visão geral, métricas, distribuição por faixa e Top 20 pares mais críticos.
- `high_similarity.md`: pares entre `85.0%` e `100.0%` (candidatos imediatos a refatoração/abstração).
- `medium_similarity.md`: pares entre `--threshold` (padrão `60.0%`) e `84.99%` (padrões paralelos para revisão).
- `full_report.json`: dados estruturados completos (`arquivo_a`, `simbolo_a`, `linha_a`, `nos_a`, `arquivo_b`, `simbolo_b`, `linha_b`, `nos_b`, `similarity_pct`, `tipo`).
