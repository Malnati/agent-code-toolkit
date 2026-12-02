# Análise de Duplicidade Estrutural TypeScript (regra permanente)

Vale para todos os motores de agente desta máquina (**Codex**, **Cursor**,
**Claude**, **Antigravity**, **OpenCode** e **GitHub Copilot**) sempre que
auditarem, revisarem, refatorarem ou expandirem um repositório destino que
contenha TypeScript (`.ts`) ou TSX (`.tsx`).

Soma-se a `rules/structural-similarity-analysis.md`, não a substitui. Onde as
duas falarem do mesmo passo, vale a mais específica para a linguagem do alvo.

## Ferramenta canônica

O analisador estático determinístico `ts-ast-similarity` (TypeScript Compiler
API + canonicalização de AST + AST 3-grams + índice de Jaccard exato, **sem uso
de IA ou LLM**) vive versionado em:

- Pacote: `tools/ts-ast-similarity/` no repositório `orca-agent-governance`
- Runtime global instalado: `~/bin/ts-ast-similarity/`

Requer **Node.js 22.18 ou superior**. Não há passo de build nem `dist/`: o
pacote roda `.ts` direto, por remoção de tipos do próprio Node. A única
dependência de runtime é `typescript`; faltando o `node_modules` local, a
ferramenta procura a instalação global do npm antes de falhar com o comando
exato a executar.

## Por que a Compiler API

Usar `ts.createSourceFile` da própria TypeScript Compiler API, em vez de regex
ou parser genérico, garante suporte nativo a sintaxes de TypeScript 5+,
decorators, generics, JSX/TSX e tipos complexos sem falha de sintaxe. A
normalização de interfaces e DTOs para `$TYPE` é o que revela quando duas
funções ou dois serviços repetem a mesma lógica de negócio sobre modelos de
dados diferentes.

## Comando padrão de execução

Ao auditar, revisar ou refatorar qualquer repositório destino `<repo_destino>`
que contenha TypeScript, execute:

```bash
node "$HOME/bin/ts-ast-similarity/src/cli.ts" \
  --target "<repo_destino>" \
  --output-dir "<repo_destino>/.report/ts-similarity"
```

Equivalente a partir da raiz do repositório `orca-agent-governance`, pelo
wrapper que confere o runtime e o pacote antes de invocar:

```bash
python3 scripts/analyze_similarity.py --lang ts \
  --target "<repo_destino>" \
  --output-dir "<repo_destino>/.report/ts-similarity"
```

> `<repo_destino>` é **marcador de posição**: troque pelo caminho real do
> repositório antes de executar. Passando o marcador literal, o analisador
> reprova com `ERRO: diretório alvo inexistente ou inválido` — comportamento
> correto, não falha da ferramenta.

Sem `--output-dir`, a saída vai para `<repo_destino>/.report/ts-similarity`.

Flags úteis: `--threshold` (padrão `60`), `--min-nodes` (padrão `15`), `--k`
(padrão `3`), `--max-pairs` (padrão `5000`), `--exclude <diretório>`,
`--include-tests`, `--include-nested` e `--json-summary`.

Em repositório grande, a lista detalhada é truncada em `--max-pairs` pares de
maior similaridade, mas `summary.md` e `full_report.json` continuam informando a
contagem total exata e declaram o truncamento. Suba `--threshold` antes de subir
`--max-pairs`: relatório com centenas de milhares de linhas não é acionável.

## Escopo da extração

- `FunctionDeclaration`
- `MethodDeclaration` (qualificado como `Classe.metodo`)
- `ClassDeclaration`
- `ArrowFunction` e `FunctionExpression` atribuídas a `VariableDeclaration` ou
  `PropertyDeclaration` — inclui componentes funcionais React e custom hooks

Ignorados por padrão: `.git`, `node_modules`, `dist`, `build`, `.next`,
`.report`, `coverage`, `.turbo`, `.vite`, `__tests__/` e arquivos
`*.test.ts(x)` / `*.spec.ts(x)` (entram com `--include-tests`), arquivos de
declaração `.d.ts` / `.d.mts` / `.d.cts`, symlinks e símbolos triviais com
menos de `--min-nodes` nós.

## Canonicalização

Substituídos: identificadores por `$VAR`, tipos nomeados (`TypeReference`,
`PropertySignature`) por `$TYPE` sem descer nos filhos, e literais
(`StringLiteral`, `NumericLiteral`, `BigIntLiteral`,
`NoSubstitutionTemplateLiteral`, `RegularExpressionLiteral`, `TrueKeyword`,
`FalseKeyword`, `NullKeyword`) por `$LIT`.

Preservados: palavras-chave, operadores binários e unários, fluxo de controle
(`IfStatement`, `ForStatement`, `ForOfStatement`, `WhileStatement`,
`TryStatement`, `SwitchStatement`, `AwaitExpression`, `ReturnStatement`),
estrutura JSX e chamadas de método.

## Protocolo de leitura incremental (proteção de contexto)

A saída é obrigatoriamente particionada dentro de
`<repo_destino>/.report/ts-similarity/`:

1. **`summary.md`** — ler primeiro: métricas, distribuição por faixa e Top 20
   pares mais críticos.
2. **`high_similarity.md`** — abrir em seguida para pares entre `85.0%` e
   `100.0%` (candidatos imediatos a refatoração, extração de helper ou
   abstração compartilhada).
3. **`medium_similarity.md`** — consultar sob demanda para pares entre o limiar
   e `84.9%` (padrões paralelos que merecem revisão).
4. **`full_report.json`** — usar apenas para processamento programático ou
   filtragem exata.

**Antes de implementar novas funções, hooks, serviços ou classes** em um
repositório destino durante auditoria, revisão ou refatoração, consulte
`summary.md` e `high_similarity.md` para reaproveitar ou consolidar estruturas
já existentes em vez de introduzir duplicação estrutural.

## Alvo sem TypeScript não é erro

Repositório destino sem nenhum arquivo `.ts`/`.tsx` gera os quatro artefatos
normalmente, registra `0 arquivos .ts/.tsx encontrados` em `summary.md` e sai
com código `0`. Não trate isso como falha nem pule o passo por antecipação.

## Versionamento de `.report/`

Adicione `.report/` ao `.gitignore` do repositório destino caso ainda não esteja
ignorado (salvo política explícita em contrário do projeto), evitando poluir
commits com relatórios gerados.

## Propagação entre motores

Esta regra é propagada via `rules/propagated-rules.json` (id `tssimilarity`),
seção `rules/ts-ast-similarity.section.md` e alvos em
`rules/ts-ast-similarity-targets.json`, cobrindo os seis motores. Cobertura por
teste: `tests/test_ts_ast_similarity_governance.py`.
