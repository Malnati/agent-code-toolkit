# Análise de Duplicidade Estrutural (regra permanente)

Vale para todos os motores de agente desta máquina (**Codex**, **Cursor**, **Claude**, **Antigravity**, **OpenCode** e **GitHub Copilot**) sempre que auditarem, refatorarem ou expandirem um repositório destino em Python (`.py`) ou TypeScript (`.ts`, `.tsx`).

## Ferramenta canônica

O analisador estático determinístico `ast-similarity` (Tree-sitter + canonicalização de AST + AST 3-grams + índice de Jaccard exato, sem uso de IA/LLM) vive versionado em:

- Pacote: `tools/ast-similarity/` no repositório `orca-agent-governance`
- Wrapper relativo do repositório: `scripts/analyze_similarity.py`
- Comando global conveniente: `~/bin/ast-similarity`

## Comando padrão de execução

Ao auditar ou refatorar qualquer repositório destino `<repo_destino>`, execute:

```bash
uv run --project "$HOME/GitHub/malnati/orca-agent-governance/tools/ast-similarity" \
  ast-similarity \
  --target "<repo_destino>" \
  --output-dir "<repo_destino>/.report/similarity"
```

Ou via wrapper global (equivalente):

```bash
~/bin/ast-similarity \
  --target "<repo_destino>" \
  --output-dir "<repo_destino>/.report/similarity"
```

## Protocolo de leitura incremental (proteção de contexto)

A saída é obrigatoriamente particionada dentro de `<repo_destino>/.report/similarity/`:

1. **`summary.md`** — ler primeiro: visão geral, contagens, distribuição por faixa e Top 20 pares mais críticos.
2. **`high_similarity.md`** — abrir em seguida para pares entre `85.0%` e `100.0%` (candidatos imediatos a refatoração/abstração compartilhada).
3. **`medium_similarity.md`** — consultar sob demanda para pares entre `60.0%` e `84.9%` (padrões paralelos que merecem revisão).
4. **`full_report.json`** — usar apenas quando precisar de processamento programático ou filtragem exata.

Antes de criar novas funções, métodos ou classes em um repositório destino durante auditoria ou refatoração, consulte `summary.md` e `high_similarity.md` para reaproveitar ou consolidar estruturas já existentes em vez de introduzir duplicação estrutural.

## Versionamento de `.report/`

Adicione `.report/` ao `.gitignore` do repositório destino caso ainda não esteja ignorado (salvo política explícita em contrário do projeto), evitando poluir commits com relatórios gerados.

## Propagação entre motores

Esta regra é propagada via `rules/propagated-rules.json` (id `similarity`), seção `rules/structural-similarity-analysis.section.md` e alvos em `rules/similarity-rule-targets.json` cobrindo os seis motores.
