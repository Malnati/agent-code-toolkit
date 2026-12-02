/**
 * Escrita particionada dos relatorios em `.report/ts-similarity/`.
 *
 * Quatro arquivos sempre, inclusive quando nada foi encontrado: um resumo
 * curto que cabe no contexto, duas faixas separadas e o JSON completo. Isso
 * evita o relatorio monolitico que ninguem le.
 */
import { mkdirSync, writeFileSync } from "node:fs";
import path from "node:path";
import { HIGH_BAND_MIN, type SimilarityPair } from "./scorer.ts";
import type { ExtractionStats } from "./parser.ts";

export interface ReportInput {
  readonly target: string;
  readonly outputDir: string;
  readonly stats: ExtractionStats;
  /** Pares retidos, ja ordenados. */
  readonly pairs: readonly SimilarityPair[];
  readonly threshold: number;
  readonly minNodes: number;
  readonly k: number;
  readonly includeTests: boolean;
  /** Contagem exata de pares acima do limiar; igual a `pairs.length` sem corte. */
  readonly totalPairs?: number;
  /** Teto de retencao aplicado a lista detalhada. */
  readonly maxPairs?: number;
}

export interface ReportResult {
  readonly outputDir: string;
  readonly filesScanned: number;
  readonly symbolsExtracted: number;
  readonly trivialSkipped: number;
  readonly totalPairs: number;
  readonly retainedPairs: number;
  readonly truncated: boolean;
  readonly highCount: number;
  readonly mediumCount: number;
  readonly topPair: SimilarityPair | null;
  readonly files: readonly string[];
}

const SUMMARY_FILE = "summary.md";
const HIGH_FILE = "high_similarity.md";
const MEDIUM_FILE = "medium_similarity.md";
const JSON_FILE = "full_report.json";

function formatPct(value: number): string {
  return `${value.toFixed(1)}%`;
}

function renderPairRows(pairs: readonly SimilarityPair[]): string[] {
  if (pairs.length === 0) {
    return ["Nenhum par encontrado nesta faixa."];
  }
  const rows = [
    "| # | Similaridade | Tipo | Origem A | Nós A | Origem B | Nós B |",
    "| ---: | ---: | :--- | :--- | ---: | :--- | ---: |",
  ];
  pairs.forEach((pair, index) => {
    const originA = `\`${pair.fileA}:${pair.lineA}\` — \`${pair.symbolA}\``;
    const originB = `\`${pair.fileB}:${pair.lineB}\` — \`${pair.symbolB}\``;
    rows.push(
      `| ${index + 1} | **${formatPct(pair.similarityPct)}** | \`${pair.kind}\` ` +
        `| ${originA} | ${pair.nodesA} nós | ${originB} | ${pair.nodesB} nós |`,
    );
  });
  return rows;
}

function renderSummary(input: ReportInput, high: readonly SimilarityPair[], medium: readonly SimilarityPair[]): string {
  const total = input.totalPairs ?? input.pairs.length;
  const truncated = total > input.pairs.length;
  const emptyNotice =
    input.stats.filesScanned === 0
      ? ["> **0 arquivos `.ts`/`.tsx` encontrados** no alvo. Nenhum par a comparar.", ""]
      : [];
  const truncationNotice = truncated
    ? [
        `> **Lista detalhada truncada.** ${total} pares atingiram o limiar; os ${input.pairs.length} ` +
          "de maior similaridade estão nos relatórios por faixa. Suba o limiar com `--threshold` ou o " +
          "teto com `--max-pairs` para ver mais.",
        "",
      ]
    : [];

  const lines: string[] = [
    "# Relatório de Similaridade Estrutural TypeScript — Resumo",
    "",
    ...emptyNotice,
    ...truncationNotice,
    "## Visão Geral",
    "",
    `- **Alvo analisado:** \`${input.target}\``,
    `- **Arquivos analisados (\`.ts\`, \`.tsx\`):** ${input.stats.filesScanned}`,
    `- **Símbolos analisados (AST ≥ ${input.minNodes} nós):** ${input.stats.symbolsExtracted}`,
    `- **Símbolos triviais descartados (< ${input.minNodes} nós):** ${input.stats.trivialSkipped}`,
    `- **Arquivos ilegíveis ignorados:** ${input.stats.filesSkippedError}`,
    `- **Parâmetros:** \`threshold = ${formatPct(input.threshold)}\`, \`min_nodes = ${input.minNodes}\`, ` +
      `\`k = ${input.k}\`, \`include_tests = ${String(input.includeTests)}\``,
    `- **Total de pares ≥ ${formatPct(input.threshold)}:** ${total}`,
    `- **Pares retidos no relatório detalhado:** ${input.pairs.length}` +
      (truncated ? ` (teto \`--max-pairs = ${String(input.maxPairs ?? input.pairs.length)}\`)` : " (sem corte)"),
    "",
    "## Distribuição por Faixa",
    "",
    "| Faixa | Quantidade | Arquivo Detalhado |",
    "| :--- | ---: | :--- |",
    `| **Alta (85.0% – 100.0%)** | ${high.length} | \`${HIGH_FILE}\` |`,
    `| **Média (${formatPct(input.threshold)} – 84.9%)** | ${medium.length} | \`${MEDIUM_FILE}\` |`,
    `| **Completo (JSON)** | ${input.pairs.length} | \`${JSON_FILE}\` |`,
    "",
    `Faixas contadas sobre os ${input.pairs.length} pares retidos.`,
    "",
    "## Top 20 Pares Mais Críticos",
    "",
    ...renderPairRows(input.pairs.slice(0, 20)),
    "",
  ];
  return lines.join("\n");
}

function renderBand(title: string, subtitle: string, pairs: readonly SimilarityPair[]): string {
  return [
    `# ${title}`,
    "",
    subtitle,
    "",
    `Total nesta faixa: **${pairs.length}** par(es).`,
    "",
    ...renderPairRows(pairs),
    "",
  ].join("\n");
}

/** Grava os quatro artefatos e devolve os numeros do resumo. */
export function writeReports(input: ReportInput): ReportResult {
  mkdirSync(input.outputDir, { recursive: true });

  const high = input.pairs.filter((pair) => pair.similarityPct >= HIGH_BAND_MIN);
  const medium = input.pairs.filter((pair) => pair.similarityPct < HIGH_BAND_MIN);

  writeFileSync(path.join(input.outputDir, SUMMARY_FILE), renderSummary(input, high, medium), "utf8");

  writeFileSync(
    path.join(input.outputDir, HIGH_FILE),
    renderBand(
      "Alta Similaridade Estrutural (85.0% – 100.0%)",
      "Candidatos imediatos a refatoração, extração de helper ou abstração compartilhada.",
      high,
    ),
    "utf8",
  );

  writeFileSync(
    path.join(input.outputDir, MEDIUM_FILE),
    renderBand(
      `Similaridade Estrutural Média (${formatPct(input.threshold)} – 84.9%)`,
      "Padrões estruturais paralelos que merecem revisão antes de introduzir novas abstrações.",
      medium,
    ),
    "utf8",
  );

  const payload = {
    metadata: {
      target: input.target,
      filesScanned: input.stats.filesScanned,
      symbolsExtracted: input.stats.symbolsExtracted,
      trivialSkipped: input.stats.trivialSkipped,
      filesSkippedError: input.stats.filesSkippedError,
      threshold: input.threshold,
      minNodes: input.minNodes,
      k: input.k,
      includeTests: input.includeTests,
      totalPairs: input.totalPairs ?? input.pairs.length,
      retainedPairs: input.pairs.length,
      truncated: (input.totalPairs ?? input.pairs.length) > input.pairs.length,
      maxPairs: input.maxPairs ?? input.pairs.length,
      highCount: high.length,
      mediumCount: medium.length,
    },
    pairs: input.pairs,
  };
  writeFileSync(path.join(input.outputDir, JSON_FILE), `${JSON.stringify(payload, null, 2)}\n`, "utf8");

  return {
    outputDir: input.outputDir,
    filesScanned: input.stats.filesScanned,
    symbolsExtracted: input.stats.symbolsExtracted,
    trivialSkipped: input.stats.trivialSkipped,
    totalPairs: input.totalPairs ?? input.pairs.length,
    retainedPairs: input.pairs.length,
    truncated: (input.totalPairs ?? input.pairs.length) > input.pairs.length,
    highCount: high.length,
    mediumCount: medium.length,
    topPair: input.pairs[0] ?? null,
    files: [SUMMARY_FILE, HIGH_FILE, MEDIUM_FILE, JSON_FILE],
  };
}
