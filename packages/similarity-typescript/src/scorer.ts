/**
 * Pontuacao de similaridade: AST k-grams + indice de Jaccard exato.
 *
 * Nada de heuristica nem de modelo: o conjunto de subcaminhos estruturais de
 * cada simbolo e comparado par a par, e o percentual e a razao exata entre
 * intersecao e uniao desses conjuntos.
 *
 * Tres decisoes mantem o custo viavel em repositorio grande (milhares de
 * arquivos) sem abrir mao da exatidao:
 *
 * 1. **Internacao de k-gramas.** Cada k-grama distinto recebe um inteiro. O
 *    conjunto de um simbolo e um `Int32Array` ordenado, nao um `Set<string>`.
 *    Guardar milhoes de strings repetidas estourava a heap do Node.
 * 2. **Poda exata por tamanho.** Como `|A inter B| <= min` e `|A uniao B| >=
 *    max`, o teto do Jaccard e `min/max`. Varrendo os simbolos em ordem
 *    crescente de tamanho, o laco interno para no primeiro conjunto grande
 *    demais para atingir o limiar. Nenhum par verdadeiro e perdido.
 * 3. **Retencao limitada.** Acima de `--max-pairs`, apenas os melhores pares
 *    ficam retidos, mas a contagem total continua exata. Relatorio com
 *    centenas de milhares de linhas nao e legivel nem cabe em memoria.
 */
import type { SymbolKind } from "./parser.ts";

/** Piso da faixa alta nos relatorios. */
export const HIGH_BAND_MIN = 85;

/** Teto padrao de pares retidos no relatorio detalhado. */
export const DEFAULT_MAX_PAIRS = 5000;

export interface ScorableSymbol {
  readonly file: string;
  readonly symbol: string;
  readonly kind: SymbolKind;
  readonly line: number;
  readonly startPos: number;
  readonly endPos: number;
  readonly nodeCount: number;
  /** Fluxo de tokens; presente no caminho por arquivo. */
  readonly tokens?: readonly string[];
  /** Conjunto de k-gramas internados e ordenado; presente na varredura ampla. */
  readonly gramIds?: Int32Array;
}

export interface SimilarityPair {
  readonly fileA: string;
  readonly symbolA: string;
  readonly lineA: number;
  readonly nodesA: number;
  readonly kindA: SymbolKind;
  readonly fileB: string;
  readonly symbolB: string;
  readonly lineB: number;
  readonly nodesB: number;
  readonly kindB: SymbolKind;
  readonly similarityPct: number;
  /** `kindA` quando iguais; `kindA / kindB` quando a semelhanca cruza tipos. */
  readonly kind: string;
}

export interface ScoringOptions {
  readonly threshold?: number;
  readonly k?: number;
  readonly includeNested?: boolean;
  readonly maxPairs?: number;
}

export interface ScoringResult {
  /** Pares retidos, do maior para o menor percentual. */
  readonly pairs: readonly SimilarityPair[];
  /** Contagem exata de pares que atingiram o limiar, mesmo acima do teto. */
  readonly totalPairs: number;
  /** `true` quando `totalPairs` excedeu `maxPairs` e a lista foi truncada. */
  readonly truncated: boolean;
}

export interface GramInterner {
  /** Converte um fluxo de tokens em conjunto ordenado de ids. */
  intern(tokens: readonly string[], k: number): Int32Array;
  /** Quantidade de k-gramas distintos vistos ate agora. */
  readonly size: number;
}

/**
 * Conjunto de k-gramas estruturais em texto. Com menos de `k` tokens, o fluxo
 * inteiro vira um unico grama, para que simbolos curtos ainda sejam
 * comparaveis entre si em vez de virarem conjunto vazio.
 */
export function buildGrams(tokens: readonly string[], k: number): Set<string> {
  const grams = new Set<string>();
  if (tokens.length === 0) {
    return grams;
  }
  if (tokens.length < k) {
    grams.add(tokens.join(">"));
    return grams;
  }
  for (let index = 0; index + k <= tokens.length; index += 1) {
    grams.add(tokens.slice(index, index + k).join(">"));
  }
  return grams;
}

/**
 * Cria um internador de k-gramas. Ids iguais significam gramas iguais: a
 * comparacao continua exata, sem risco de colisao de hash.
 */
export function createGramInterner(): GramInterner {
  const ids = new Map<string, number>();
  return {
    intern(tokens: readonly string[], k: number): Int32Array {
      const seen = new Set<number>();
      const push = (gram: string): void => {
        let id = ids.get(gram);
        if (id === undefined) {
          id = ids.size;
          ids.set(gram, id);
        }
        seen.add(id);
      };
      if (tokens.length > 0) {
        if (tokens.length < k) {
          push(tokens.join(">"));
        } else {
          for (let index = 0; index + k <= tokens.length; index += 1) {
            push(tokens.slice(index, index + k).join(">"));
          }
        }
      }
      const result = Int32Array.from(seen);
      result.sort();
      return result;
    },
    get size(): number {
      return ids.size;
    },
  };
}

/** Jaccard exato em percentual (0 a 100) para conjuntos de texto. */
export function jaccardPct(a: ReadonlySet<string>, b: ReadonlySet<string>): number {
  if (a.size === 0 && b.size === 0) {
    return 0;
  }
  const [small, large] = a.size <= b.size ? [a, b] : [b, a];
  let intersection = 0;
  for (const gram of small) {
    if (large.has(gram)) {
      intersection += 1;
    }
  }
  const union = a.size + b.size - intersection;
  return union === 0 ? 0 : (intersection / union) * 100;
}

/** Jaccard exato em percentual para conjuntos de ids ordenados. */
export function jaccardIdsPct(a: Int32Array, b: Int32Array): number {
  if (a.length === 0 || b.length === 0) {
    return 0;
  }
  let i = 0;
  let j = 0;
  let intersection = 0;
  while (i < a.length && j < b.length) {
    const left = a[i] as number;
    const right = b[j] as number;
    if (left === right) {
      intersection += 1;
      i += 1;
      j += 1;
    } else if (left < right) {
      i += 1;
    } else {
      j += 1;
    }
  }
  const union = a.length + b.length - intersection;
  return union === 0 ? 0 : (intersection / union) * 100;
}

function roundPct(value: number): number {
  return Math.round(value * 10) / 10;
}

/** Um simbolo contem o outro no mesmo arquivo (classe e seu proprio metodo). */
function isNested(a: ScorableSymbol, b: ScorableSymbol): boolean {
  if (a.file !== b.file) {
    return false;
  }
  return (
    (a.startPos <= b.startPos && a.endPos >= b.endPos) || (b.startPos <= a.startPos && b.endPos >= a.endPos)
  );
}

/** Comparacao lexicografica estavel, sem depender de locale. */
export function byText(left: string, right: string): number {
  return left < right ? -1 : left > right ? 1 : 0;
}

/**
 * Primeiro critério nao-nulo de uma cascata de desempate.
 *
 * Os criterios sao sempre comparacoes baratas (subtracao e `byText`), entao
 * avalia-los de uma vez custa menos do que a indirecao de avaliacao tardia.
 */
export function cascade(...comparisons: readonly number[]): number {
  for (const comparison of comparisons) {
    if (comparison !== 0) {
      return comparison;
    }
  }
  return 0;
}

function compareSymbols(a: ScorableSymbol, b: ScorableSymbol): number {
  return cascade(
    byText(a.file, b.file),
    a.line - b.line,
    a.startPos - b.startPos,
    byText(a.symbol, b.symbol),
  );
}

function describeKind(a: SymbolKind, b: SymbolKind): string {
  return a === b ? a : `${a} / ${b}`;
}

/** Ordem total e deterministica dos pares no relatorio. */
export function comparePairs(x: SimilarityPair, y: SimilarityPair): number {
  return cascade(
    y.similarityPct - x.similarityPct,
    byText(x.fileA, y.fileA),
    x.lineA - y.lineA,
    byText(x.fileB, y.fileB),
    x.lineB - y.lineB,
    byText(x.symbolA, y.symbolA),
    byText(x.symbolB, y.symbolB),
  );
}

/**
 * Compara todos os pares e devolve os que atingem o limiar, do maior para o
 * menor percentual, com desempate deterministico por arquivo e linha.
 */
export function scoreSymbols(symbols: readonly ScorableSymbol[], options: ScoringOptions = {}): ScoringResult {
  const threshold = options.threshold ?? 60;
  const k = options.k ?? 3;
  const includeNested = options.includeNested ?? false;
  const maxPairs = Math.max(1, options.maxPairs ?? DEFAULT_MAX_PAIRS);

  // Simbolo que chegou com tokens (caminho por arquivo) e internado aqui; o
  // caminho de varredura ampla ja entrega ids e nao paga nada.
  const interner = createGramInterner();
  const grams: Int32Array[] = symbols.map((entry) =>
    entry.gramIds ?? interner.intern(entry.tokens ?? [], k),
  );

  // Ordem crescente de tamanho: habilita o `break` exato do laco interno.
  const order = symbols
    .map((_, index) => index)
    .filter((index) => (grams[index]?.length ?? 0) > 0)
    .sort((left, right) => {
      const sizeLeft = grams[left]?.length ?? 0;
      const sizeRight = grams[right]?.length ?? 0;
      if (sizeLeft !== sizeRight) {
        return sizeLeft - sizeRight;
      }
      const a = symbols[left];
      const b = symbols[right];
      return a !== undefined && b !== undefined ? compareSymbols(a, b) : left - right;
    });

  const retained: SimilarityPair[] = [];
  const flushAt = maxPairs * 2;
  let totalPairs = 0;

  const trim = (): void => {
    retained.sort(comparePairs);
    retained.length = Math.min(retained.length, maxPairs);
  };

  for (let outer = 0; outer < order.length; outer += 1) {
    const leftIndex = order[outer] as number;
    const left = symbols[leftIndex];
    const leftGrams = grams[leftIndex];
    if (left === undefined || leftGrams === undefined) {
      continue;
    }
    // Teto do Jaccard e leftGrams.length / rightGrams.length; acima deste
    // tamanho nenhum par alcanca o limiar, e a lista esta ordenada.
    const sizeLimit = threshold <= 0 ? Number.POSITIVE_INFINITY : (leftGrams.length * 100) / threshold;

    for (let inner = outer + 1; inner < order.length; inner += 1) {
      const rightIndex = order[inner] as number;
      const rightGrams = grams[rightIndex];
      if (rightGrams === undefined) {
        continue;
      }
      if (rightGrams.length > sizeLimit) {
        break;
      }
      const right = symbols[rightIndex];
      if (right === undefined) {
        continue;
      }
      if (!includeNested && isNested(left, right)) {
        continue;
      }

      const raw = jaccardIdsPct(leftGrams, rightGrams);
      if (raw < threshold) {
        continue;
      }

      totalPairs += 1;
      const [a, b] = compareSymbols(left, right) <= 0 ? [left, right] : [right, left];
      retained.push({
        fileA: a.file,
        symbolA: a.symbol,
        lineA: a.line,
        nodesA: a.nodeCount,
        kindA: a.kind,
        fileB: b.file,
        symbolB: b.symbol,
        lineB: b.line,
        nodesB: b.nodeCount,
        kindB: b.kind,
        similarityPct: roundPct(raw),
        kind: describeKind(a.kind, b.kind),
      });
      if (retained.length >= flushAt) {
        trim();
      }
    }
  }

  trim();
  return { pairs: retained, totalPairs, truncated: totalPairs > retained.length };
}

/**
 * Atalho historico que devolve so a lista de pares. Mantido porque o contrato
 * por arquivo e mais simples de ler nos testes.
 */
export function findSimilarPairs(
  symbols: readonly ScorableSymbol[],
  options: ScoringOptions = {},
): SimilarityPair[] {
  return [...scoreSymbols(symbols, options).pairs];
}
