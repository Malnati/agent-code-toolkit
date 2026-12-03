#!/usr/bin/env node
/**
 * Interface de linha de comando do ts-ast-similarity.
 *
 * Determinista e sem IA: mesma entrada, mesmos relatorios, byte a byte.
 */
import path from "node:path";
import os from "node:os";
import process from "node:process";
import { parseArgs } from "node:util";
import { loadTypeScript, packageRoot } from "./compiler.ts";
import { extractSymbols, isDirectory } from "./parser.ts";
import { DEFAULT_MAX_PAIRS, scoreSymbols } from "./scorer.ts";
import { writeReports } from "./reporter.ts";

const DEFAULT_THRESHOLD = 60;
const DEFAULT_MIN_NODES = 15;
const DEFAULT_K = 3;
const DEFAULT_PAIR_CAP = DEFAULT_MAX_PAIRS;
const MIN_NODE_MAJOR = 22;
const MIN_NODE_MINOR = 18;

const USAGE = `ts-ast-similarity — analisador estático determinístico de similaridade estrutural (.ts e .tsx).

Uso:
  ts-ast-similarity --target <caminho_repo> [--output-dir <caminho>] [opções]

Opções:
  --target <caminho>       Repositório ou diretório a analisar (obrigatório).
  --output-dir <caminho>   Saída dos relatórios (padrão: <target>/.report/ts-similarity).
  --threshold <número>     Limiar mínimo de similaridade, de 0 a 100 (padrão: ${DEFAULT_THRESHOLD}).
  --min-nodes <inteiro>    Mínimo de nós AST por símbolo (padrão: ${DEFAULT_MIN_NODES}).
  --k <inteiro>            Tamanho dos AST k-grams estruturais (padrão: ${DEFAULT_K}).
  --max-pairs <inteiro>    Teto de pares retidos no relatório detalhado (padrão: ${DEFAULT_PAIR_CAP}).
  --exclude <diretório>    Nome de diretório adicional a ignorar (repetível).
  --include-tests          Inclui __tests__/ e arquivos *.test.ts(x) / *.spec.ts(x).
  --include-nested         Compara símbolo pai com símbolo aninhado no mesmo arquivo.
  --json-summary           Imprime o resumo numérico em JSON no stdout.
  -h, --help               Mostra esta ajuda.

Saída em <output-dir>: summary.md, high_similarity.md, medium_similarity.md, full_report.json.`;

function fail(message: string, nextStep: string): never {
  process.stderr.write(`${message}\n`);
  process.stderr.write(`Próximo passo: ${nextStep}\n`);
  process.exit(2);
}

function checkNodeVersion(): void {
  const [major = 0, minor = 0] = process.versions.node.split(".").map((part) => Number.parseInt(part, 10));
  const supported = major > MIN_NODE_MAJOR || (major === MIN_NODE_MAJOR && minor >= MIN_NODE_MINOR);
  if (!supported) {
    fail(
      `ERRO: Node.js ${MIN_NODE_MAJOR}.${MIN_NODE_MINOR} ou superior é necessário para executar TypeScript sem build (observado: ${process.versions.node}).`,
      `atualize o Node.js (nvm install 22 ou brew upgrade node) e reexecute ts-ast-similarity de ${packageRoot()}.`,
    );
  }
}

function expandHome(candidate: string): string {
  if (candidate === "~") {
    return os.homedir();
  }
  if (candidate.startsWith("~/")) {
    return path.join(os.homedir(), candidate.slice(2));
  }
  return candidate;
}

function parseNumber(raw: string, flag: string): number {
  const value = Number(raw);
  if (!Number.isFinite(value)) {
    fail(
      `ERRO: ${flag} não é um número válido (recebido: ${raw}).`,
      `informe um número em ${flag} (ex.: ${flag} ${flag === "--threshold" ? "60" : "15"}).`,
    );
  }
  return value;
}

interface CliOptions {
  readonly target: string;
  readonly outputDir: string;
  readonly threshold: number;
  readonly minNodes: number;
  readonly k: number;
  readonly maxPairs: number;
  readonly excludes: readonly string[];
  readonly includeTests: boolean;
  readonly includeNested: boolean;
  readonly jsonSummary: boolean;
}

function parseRawArgs(argv: readonly string[]) {
  try {
    return parseArgs({
      args: [...argv],
      options: {
        target: { type: "string" },
        "output-dir": { type: "string" },
        threshold: { type: "string" },
        "min-nodes": { type: "string" },
        k: { type: "string" },
        "max-pairs": { type: "string" },
        exclude: { type: "string", multiple: true },
        "include-tests": { type: "boolean", default: false },
        "include-nested": { type: "boolean", default: false },
        "json-summary": { type: "boolean", default: false },
        help: { type: "boolean", short: "h", default: false },
      },
      allowPositionals: false,
    });
  } catch (error) {
    const detail = error instanceof Error ? error.message : String(error);
    fail(`ERRO: argumento inválido: ${detail}`, "revise a sintaxe com ts-ast-similarity --help e reexecute.");
  }
}

/** Interpreta e valida os argumentos; falha fechada com próximo passo. */
export function parseCliOptions(argv: readonly string[]): CliOptions | null {
  const values = parseRawArgs(argv).values;
  if (values.help === true) {
    process.stdout.write(`${USAGE}\n`);
    return null;
  }

  const rawTarget = values.target;
  if (rawTarget === undefined || rawTarget.trim() === "") {
    fail(
      "ERRO: --target é obrigatório e não foi informado.",
      "informe o diretório a analisar em --target <caminho_repo> e reexecute ts-ast-similarity.",
    );
  }

  const target = path.resolve(expandHome(rawTarget));
  if (!isDirectory(target)) {
    fail(
      `ERRO: diretório alvo inexistente ou inválido: ${target}`,
      "informe um diretório existente em --target <caminho_repo> e reexecute ts-ast-similarity.",
    );
  }

  const threshold = values.threshold === undefined ? DEFAULT_THRESHOLD : parseNumber(values.threshold, "--threshold");
  if (threshold < 0 || threshold > 100) {
    fail(
      `ERRO: --threshold fora da faixa permitida [0, 100]: ${threshold}`,
      "informe um valor entre 0 e 100 em --threshold (ex.: --threshold 60).",
    );
  }

  const minNodes = values["min-nodes"] === undefined ? DEFAULT_MIN_NODES : parseNumber(values["min-nodes"], "--min-nodes");
  if (!Number.isInteger(minNodes) || minNodes < 1) {
    fail(
      `ERRO: --min-nodes deve ser inteiro >= 1 (recebido: ${minNodes}).`,
      `ajuste --min-nodes para um inteiro positivo (padrão: ${DEFAULT_MIN_NODES}).`,
    );
  }

  const k = values.k === undefined ? DEFAULT_K : parseNumber(values.k, "--k");
  if (!Number.isInteger(k) || k < 1) {
    fail(
      `ERRO: --k deve ser inteiro >= 1 (recebido: ${k}).`,
      `ajuste --k para um inteiro positivo (padrão: ${DEFAULT_K}).`,
    );
  }

  const maxPairs =
    values["max-pairs"] === undefined ? DEFAULT_PAIR_CAP : parseNumber(values["max-pairs"], "--max-pairs");
  if (!Number.isInteger(maxPairs) || maxPairs < 1) {
    fail(
      `ERRO: --max-pairs deve ser inteiro >= 1 (recebido: ${maxPairs}).`,
      `ajuste --max-pairs para um inteiro positivo (padrão: ${DEFAULT_PAIR_CAP}).`,
    );
  }

  const outputDir =
    values["output-dir"] === undefined || values["output-dir"].trim() === ""
      ? path.join(target, ".report", "ts-similarity")
      : path.resolve(expandHome(values["output-dir"]));

  return {
    target,
    outputDir,
    threshold,
    minNodes,
    k,
    maxPairs,
    excludes: values.exclude ?? [],
    includeTests: values["include-tests"] === true,
    includeNested: values["include-nested"] === true,
    jsonSummary: values["json-summary"] === true,
  };
}

/** Executa a análise completa: extração, pontuação e relatórios. */
export async function run(argv: readonly string[]): Promise<number> {
  checkNodeVersion();
  const options = parseCliOptions(argv);
  if (options === null) {
    return 0;
  }

  const api = await loadTypeScript();
  const extraction = extractSymbols(api, options.target, {
    minNodes: options.minNodes,
    includeTests: options.includeTests,
    extraExcludes: options.excludes,
    k: options.k,
  });
  const scored = scoreSymbols(extraction.symbols, {
    threshold: options.threshold,
    k: options.k,
    includeNested: options.includeNested,
    maxPairs: options.maxPairs,
  });
  const result = writeReports({
    target: options.target,
    outputDir: options.outputDir,
    stats: extraction.stats,
    pairs: scored.pairs,
    totalPairs: scored.totalPairs,
    maxPairs: options.maxPairs,
    threshold: options.threshold,
    minNodes: options.minNodes,
    k: options.k,
    includeTests: options.includeTests,
  });

  if (options.jsonSummary) {
    process.stdout.write(`${JSON.stringify(result, null, 2)}\n`);
    process.stderr.write("[LOG] Análise gravada. Próximo passo: consulte summary.md no diretório de saída.\n");
    return 0;
  }

  const top =
    result.topPair === null
      ? "nenhum"
      : `${result.topPair.similarityPct.toFixed(1)}% (${result.topPair.fileA}:${result.topPair.lineA} <-> ` +
        `${result.topPair.fileB}:${result.topPair.lineB})`;
  process.stdout.write(
    `[LOG] ts-ast-similarity: PASS (${result.filesScanned} arquivos, ${result.symbolsExtracted} símbolos, ` +
      `${result.totalPairs} pares >= ${options.threshold.toFixed(1)}% ` +
      `[alta=${result.highCount}, média=${result.mediumCount}` +
      `${result.truncated ? `, retidos=${result.retainedPairs}` : ""}], topo=${top}). ` +
      `Próximo passo: consulte summary.md. Relatórios gravados em: ${result.outputDir}\n`,
  );
  return 0;
}

const invokedDirectly = process.argv[1] !== undefined && import.meta.filename === path.resolve(process.argv[1]);
if (invokedDirectly) {
  try {
    process.exitCode = await run(process.argv.slice(2));
  } catch (error) {
    const detail = error instanceof Error ? error.message : String(error);
    process.stderr.write(`${detail.startsWith("ERRO:") ? detail : `ERRO: ${detail}`}\n`);
    if (!detail.includes("Proximo passo:") && !detail.includes("Próximo passo:")) {
      process.stderr.write(
        `Próximo passo: confirme o alvo com ts-ast-similarity --help e reexecute a partir de ${packageRoot()}.\n`,
      );
    }
    process.exitCode = 1;
  }
}
