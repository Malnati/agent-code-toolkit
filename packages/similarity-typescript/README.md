# ts-ast-similarity

Analisador estático **determinístico** (sem IA, sem LLM) de similaridade
estrutural para TypeScript e TSX. Identifica funções, métodos, classes, arrow
functions, componentes React e custom hooks com alta semelhança estrutural e
classifica cada par por **percentual de 0% a 100%**.

Mesma entrada produz os mesmos relatórios, byte a byte.

## Por que a Compiler API e não um parser genérico

A extração usa `ts.createSourceFile` da própria **TypeScript Compiler API**, sem
programa, sem type checker e sem o `tsconfig.json` do alvo. Isso dá suporte
nativo a TypeScript 5+, decorators, generics, JSX/TSX e tipos complexos sem erro
de sintaxe, e permite rodar em qualquer repositório sem instalar as dependências
dele.

## Instalação

Requer **Node.js 22.18 ou superior** — o pacote roda `.ts` direto, por remoção de
tipos do próprio Node, sem passo de build e sem `dist/`.

```sh
npm install --prefix packages/similarity-typescript
```

A única dependência de runtime é `typescript`. Faltando o `node_modules` local,
o analisador procura a instalação global do npm (`/opt/homebrew/lib/node_modules`,
`/usr/local/lib/node_modules`, `/usr/lib/node_modules`) antes de falhar com o
comando exato a executar.

## Uso

A partir da raiz de `agent-code-toolkit`, pelo wrapper que confere o runtime
e o pacote antes de invocar e falha com próximo passo concreto:

```sh
python3 bin/analyze-similarity --lang ts \
  --target ~/GitHub/exemplo/meu-app \
  --output-dir ~/GitHub/exemplo/meu-app/.report/ts-similarity
```

Comando instalado, de qualquer diretório:

```sh
ts-ast-similarity --target ~/GitHub/exemplo/meu-app
```

Sem `--output-dir`, a saída vai para `<target>/.report/ts-similarity`.

> Nos exemplos da documentação, `<repo_destino>` é **marcador de posição**.
> Troque pelo caminho real antes de executar; passando o marcador literal, o
> analisador reprova com `ERRO: diretório alvo inexistente ou inválido`, que é o
> comportamento correto de validação de entrada.

### Opções

| Flag | Padrão | Efeito |
| :--- | :--- | :--- |
| `--target <caminho>` | — | Diretório a analisar (obrigatório). |
| `--output-dir <caminho>` | `<target>/.report/ts-similarity` | Destino dos relatórios. |
| `--threshold <número>` | `60` | Limiar mínimo de similaridade, de 0 a 100. |
| `--min-nodes <inteiro>` | `15` | Mínimo de nós AST por símbolo. |
| `--k <inteiro>` | `3` | Tamanho dos AST k-grams estruturais. |
| `--max-pairs <inteiro>` | `5000` | Teto de pares retidos no relatório detalhado. |
| `--exclude <diretório>` | — | Diretório adicional a ignorar (repetível). |
| `--include-tests` | desligado | Inclui `__tests__/`, `*.test.ts(x)` e `*.spec.ts(x)`. |
| `--include-nested` | desligado | Compara símbolo pai com símbolo aninhado no mesmo arquivo. |
| `--json-summary` | desligado | Resumo numérico em JSON no stdout. |
| `-h`, `--help` | — | Ajuda. |

## Algoritmo

1. **Descoberta.** Varredura determinística de `.ts` e `.tsx`, podando `.git`,
   `node_modules`, `dist`, `build`, `.next`, `.report`, `coverage`, `.turbo`,
   `.vite` e (sem `--include-tests`) `__tests__/`. Arquivos de declaração
   (`.d.ts`, `.d.mts`, `.d.cts`) e symlinks são ignorados.
2. **Extração.** `FunctionDeclaration`, `MethodDeclaration` (qualificado como
   `Classe.metodo`), `ClassDeclaration`, e `ArrowFunction` / `FunctionExpression`
   atribuídas a `VariableDeclaration` ou `PropertyDeclaration` — incluindo
   componentes funcionais React e custom hooks. Desembrulha `(fn)`, `fn as T` e
   `fn satisfies T`.
3. **Canonicalização.** Identificadores viram `$VAR`; tipos nomeados
   (`TypeReference`, `PropertySignature`) viram `$TYPE` e não são percorridos;
   literais viram `$LIT`. Permanecem intactos: palavras-chave, operadores
   binários e unários, fluxo de controle (`if`, `for`, `for..of`, `while`,
   `try`, `switch`, `await`, `return`), estrutura JSX e chamadas de método.
   Colapsar o tipo é o que faz duas rotinas com a mesma lógica sobre DTOs
   diferentes casarem em 100%.
4. **Pontuação.** Conjuntos de AST k-grams (`k = 3`) e **índice de Jaccard
   exato**: `|A ∩ B| / |A ∪ B| × 100`. Antes de intersectar, aplica o limite
   superior exato `min(|A|,|B|) / max(|A|,|B|)` para descartar o par em O(1).
   Par pai/filho no mesmo arquivo é descartado, então uma classe nunca é
   acusada de clonar o próprio método.
5. **Relatório.** Saída particionada, ordenada do maior percentual para o menor,
   com desempate determinístico por arquivo e linha.

### Escala

Três decisões mantêm o custo viável em repositório grande sem abrir mão da
exatidão:

- **Internação de k-gramas.** Cada k-grama distinto recebe um inteiro, e o
  conjunto de um símbolo é um `Int32Array` ordenado. Ids iguais significam
  gramas iguais, então a comparação continua exata — não é hash, não colide.
- **Poda exata por tamanho.** Varrendo os símbolos em ordem crescente de
  tamanho de conjunto, o laço interno para no primeiro conjunto grande demais
  para atingir o limiar. Nenhum par verdadeiro é perdido; a suíte prova a
  equivalência contra uma referência `O(n²)` sem poda.
- **Retenção limitada.** Acima de `--max-pairs`, somente os pares de maior
  similaridade ficam retidos no relatório detalhado, mas `summary.md` e
  `full_report.json` continuam informando a **contagem total exata** e
  declaram o truncamento. Relatório com centenas de milhares de linhas não é
  legível.

Medido em um alvo real de 6.435 arquivos e 25.012 símbolos: 7.639.749 pares
acima de 60%, 5.000 retidos, 39 segundos, sem estourar a heap.

Símbolos com menos de `--min-nodes` nós são descartados como triviais. A
contagem de nós é a da travessia de normalização, coerente com os tokens que
realmente entram na comparação.

## Saída

```text
.report/ts-similarity/
├── summary.md              # métricas, distribuição por faixa, top 20 pares
├── high_similarity.md      # 85.0% – 100.0%: candidatos imediatos a refatoração
├── medium_similarity.md    # threshold – 84.9%: padrões paralelos a revisar
└── full_report.json        # metadata + pairs completos
```

Leia nesta ordem para preservar contexto: `summary.md`, depois
`high_similarity.md`, e só sob demanda `medium_similarity.md` e
`full_report.json`.

Cada item nos `.md` traz percentual exato, tipo, origem A e B
(`caminho/arquivo.ts:linha — símbolo`) e a contagem de nós de cada lado. Cada
par no JSON traz `fileA`, `symbolA`, `lineA`, `nodesA`, `fileB`, `symbolB`,
`lineB`, `nodesB`, `similarityPct` e `kind`.

Alvo sem nenhum arquivo `.ts`/`.tsx` **não é erro**: os quatro artefatos são
gravados, o `summary.md` registra `0 arquivos .ts/.tsx encontrados` e a saída é
`0`.

Mantenha `.report/` no `.gitignore` do repositório destino.

## Testes

```sh
npm test --prefix packages/similarity-typescript          # sumário conciso
OM_TEST_VERBOSE=1 npm test --prefix packages/similarity-typescript   # linha por teste
npm run typecheck --prefix packages/similarity-typescript # tsc --noEmit
```

A suíte roda em filesystem temporário, sem rede, e cobre extração,
canonicalização, pontuação, relatórios particionados e todos os caminhos de
falha da CLI. A saída padrão é só o relatório final, conforme
as convencoes de diagnostico do pacote.

## Regra permanente

Canônica: `packages/agent-rules/ts-ast-similarity.md`. Seção replicada nos seis motores:
`packages/agent-rules/ts-ast-similarity.section.md`. Alvos de propagação:
`packages/agent-rules/ts-ast-similarity-targets.json`.

Para análise de repositórios Python (ou Python e TypeScript no mesmo passe), use
o pacote irmão `tools/ast-similarity/` (Tree-sitter), regra
`packages/agent-rules/structural-similarity-analysis.md`.
