/**
 * Descoberta de arquivos e extracao de simbolos via TypeScript Compiler API.
 *
 * Usa `ts.createSourceFile` direto, sem programa nem `tsconfig` do alvo: o
 * analisador precisa da arvore sintatica, nao do type checker, e assim roda
 * em qualquer repositorio sem instalar as dependencias dele.
 */
import { readdirSync, readFileSync, statSync } from "node:fs";
import path from "node:path";
import type * as TS from "typescript";
import type { TypeScriptApi } from "./compiler.ts";
import { createNormalizer } from "./normalizer.ts";
import { createGramInterner } from "./scorer.ts";

export const SYMBOL_KINDS = {
  functionDeclaration: "FunctionDeclaration",
  methodDeclaration: "MethodDeclaration",
  classDeclaration: "ClassDeclaration",
  arrowFunction: "ArrowFunction",
  functionExpression: "FunctionExpression",
} as const;

export type SymbolKind = (typeof SYMBOL_KINDS)[keyof typeof SYMBOL_KINDS];

export interface ExtractedSymbol {
  /** Caminho POSIX relativo ao alvo. */
  readonly file: string;
  /** Nome qualificado (`Classe.metodo` quando dentro de classe). */
  readonly symbol: string;
  readonly kind: SymbolKind;
  /** Linha 1-based onde a declaracao comeca. */
  readonly line: number;
  readonly startPos: number;
  readonly endPos: number;
  readonly nodeCount: number;
  readonly tokens: readonly string[];
}

export interface ExtractionStats {
  readonly filesScanned: number;
  readonly symbolsExtracted: number;
  readonly trivialSkipped: number;
  readonly filesSkippedError: number;
}

/**
 * Simbolo pronto para pontuacao, sem o fluxo de tokens.
 *
 * Numa varredura ampla (milhares de arquivos) guardar o fluxo de tokens de
 * todos os simbolos ao mesmo tempo estourava a heap do Node. Os k-gramas sao
 * internados arquivo por arquivo e os tokens descartados em seguida.
 */
export interface IndexedSymbol {
  readonly file: string;
  readonly symbol: string;
  readonly kind: SymbolKind;
  readonly line: number;
  readonly startPos: number;
  readonly endPos: number;
  readonly nodeCount: number;
  readonly gramIds: Int32Array;
}

export interface ExtractionResult {
  readonly symbols: readonly IndexedSymbol[];
  readonly stats: ExtractionStats;
  /** k-gramas distintos vistos no alvo inteiro. */
  readonly gramCount: number;
}

export interface ExtractionOptions {
  readonly minNodes?: number;
  readonly includeTests?: boolean;
  readonly extraExcludes?: readonly string[];
  /** Tamanho dos k-grams estruturais usados na internacao. */
  readonly k?: number;
}

/** Diretorios ignorados por padrao em qualquer alvo. */
export const DEFAULT_IGNORED_DIRS: readonly string[] = [
  ".git",
  "node_modules",
  "dist",
  "build",
  ".next",
  ".report",
  "coverage",
  ".turbo",
  ".vite",
];

/** Ignorado por padrao; entra com `--include-tests`. */
export const TEST_DIR = "__tests__";

const SOURCE_EXTENSIONS: readonly string[] = [".ts", ".tsx"];
const DECLARATION_SUFFIXES: readonly string[] = [".d.ts", ".d.mts", ".d.cts"];
const TEST_FILE_PATTERN = /\.(test|spec)\.tsx?$/;

function isSourceFileName(name: string): boolean {
  if (DECLARATION_SUFFIXES.some((suffix) => name.endsWith(suffix))) {
    return false;
  }
  return SOURCE_EXTENSIONS.includes(path.extname(name));
}

/**
 * Coleta `.ts`/`.tsx` de forma deterministica (ordem alfabetica estavel),
 * podando diretorios ignorados e sem seguir symlink, que poderia sair da
 * arvore do alvo ou formar ciclo.
 */
export function collectSourceFiles(
  root: string,
  options: { includeTests?: boolean; extraExcludes?: readonly string[] } = {},
): string[] {
  const includeTests = options.includeTests ?? false;
  const ignored = new Set<string>([...DEFAULT_IGNORED_DIRS, ...(options.extraExcludes ?? [])]);
  if (!includeTests) {
    ignored.add(TEST_DIR);
  }

  const collected: string[] = [];
  const pending: string[] = [root];

  while (pending.length > 0) {
    const current = pending.pop();
    if (current === undefined) {
      break;
    }
    let entries: ReturnType<typeof readdirSync>;
    try {
      entries = readdirSync(current, { withFileTypes: true });
    } catch {
      continue;
    }
    const directories: string[] = [];
    for (const entry of [...entries].sort((a, b) => (a.name < b.name ? -1 : a.name > b.name ? 1 : 0))) {
      if (entry.isSymbolicLink()) {
        continue;
      }
      const absolute = path.join(current, entry.name);
      if (entry.isDirectory()) {
        if (!ignored.has(entry.name)) {
          directories.push(absolute);
        }
        continue;
      }
      if (!entry.isFile() || !isSourceFileName(entry.name)) {
        continue;
      }
      if (!includeTests && TEST_FILE_PATTERN.test(entry.name)) {
        continue;
      }
      collected.push(absolute);
    }
    for (let index = directories.length - 1; index >= 0; index -= 1) {
      const directory = directories[index];
      if (directory !== undefined) {
        pending.push(directory);
      }
    }
  }

  collected.sort((a, b) => (a < b ? -1 : a > b ? 1 : 0));
  return collected;
}

function qualify(scope: readonly string[], name: string): string {
  return scope.length > 0 ? [...scope, name].join(".") : name;
}

/** Desembrulha `(fn)`, `fn as T` e `fn satisfies T` ate o valor real. */
function unwrapInitializer(api: TypeScriptApi, node: TS.Expression): TS.Expression {
  let current = node;
  for (;;) {
    if (api.isParenthesizedExpression(current)) {
      current = current.expression;
      continue;
    }
    if (api.isAsExpression(current) || api.isSatisfiesExpression(current)) {
      current = current.expression;
      continue;
    }
    return current;
  }
}

function declaredName(api: TypeScriptApi, name: TS.Node | undefined): string {
  if (name === undefined) {
    return "<anonymous>";
  }
  if (api.isIdentifier(name) || api.isPrivateIdentifier(name)) {
    return name.text;
  }
  if (api.isStringLiteral(name) || api.isNumericLiteral(name)) {
    return name.text;
  }
  if (api.isComputedPropertyName(name)) {
    return "<computed>";
  }
  return "<anonymous>";
}

/** Extrai os simbolos de um unico arquivo ja lido. */
export function extractFromSource(
  api: TypeScriptApi,
  relativePath: string,
  contents: string,
  options: { minNodes?: number } = {},
): { symbols: ExtractedSymbol[]; trivialSkipped: number } {
  const minNodes = options.minNodes ?? 15;
  const normalizer = createNormalizer(api);
  const scriptKind = relativePath.endsWith(".tsx") ? api.ScriptKind.TSX : api.ScriptKind.TS;
  const sourceFile = api.createSourceFile(relativePath, contents, api.ScriptTarget.Latest, true, scriptKind);

  const symbols: ExtractedSymbol[] = [];
  let trivialSkipped = 0;

  const record = (
    measured: TS.Node,
    declaration: TS.Node,
    symbol: string,
    kind: SymbolKind,
  ): void => {
    const shape = normalizer.normalize(measured);
    if (shape.nodeCount < minNodes) {
      trivialSkipped += 1;
      return;
    }
    const line = sourceFile.getLineAndCharacterOfPosition(declaration.getStart(sourceFile)).line + 1;
    symbols.push({
      file: relativePath,
      symbol,
      kind,
      line,
      startPos: measured.getStart(sourceFile),
      endPos: measured.getEnd(),
      nodeCount: shape.nodeCount,
      tokens: shape.tokens,
    });
  };

  const visit = (node: TS.Node, classScope: string[]): void => {
    if (api.isClassDeclaration(node) || api.isClassExpression(node)) {
      const name = declaredName(api, node.name);
      record(node, node, qualify(classScope, name), SYMBOL_KINDS.classDeclaration);
      classScope.push(name);
      api.forEachChild(node, (child) => {
        visit(child, classScope);
      });
      classScope.pop();
      return;
    }

    if (api.isFunctionDeclaration(node)) {
      record(node, node, qualify(classScope, declaredName(api, node.name)), SYMBOL_KINDS.functionDeclaration);
      api.forEachChild(node, (child) => {
        visit(child, classScope);
      });
      return;
    }

    if (api.isMethodDeclaration(node)) {
      record(node, node, qualify(classScope, declaredName(api, node.name)), SYMBOL_KINDS.methodDeclaration);
      api.forEachChild(node, (child) => {
        visit(child, classScope);
      });
      return;
    }

    // Componentes funcionais React, custom hooks e servicos em `const`:
    // o no medido e a propria funcao, nao o envelope da declaracao.
    if (api.isVariableDeclaration(node) || api.isPropertyDeclaration(node)) {
      const initializer = node.initializer;
      if (initializer !== undefined) {
        const value = unwrapInitializer(api, initializer);
        if (api.isArrowFunction(value) || api.isFunctionExpression(value)) {
          const kind = api.isArrowFunction(value)
            ? SYMBOL_KINDS.arrowFunction
            : SYMBOL_KINDS.functionExpression;
          record(value, node, qualify(classScope, declaredName(api, node.name)), kind);
          api.forEachChild(value, (child) => {
            visit(child, classScope);
          });
          return;
        }
      }
    }

    api.forEachChild(node, (child) => {
      visit(child, classScope);
    });
  };

  api.forEachChild(sourceFile, (child) => {
    visit(child, []);
  });

  return { symbols, trivialSkipped };
}

/** Varre o alvo inteiro e devolve os simbolos nao triviais mais as metricas. */
export function extractSymbols(
  api: TypeScriptApi,
  target: string,
  options: ExtractionOptions = {},
): ExtractionResult {
  const root = path.resolve(target);
  const k = options.k ?? 3;
  const files = collectSourceFiles(root, {
    ...(options.includeTests === undefined ? {} : { includeTests: options.includeTests }),
    ...(options.extraExcludes === undefined ? {} : { extraExcludes: options.extraExcludes }),
  });

  const interner = createGramInterner();
  const symbols: IndexedSymbol[] = [];
  let trivialSkipped = 0;
  let filesSkippedError = 0;

  for (const absolute of files) {
    let contents: string;
    try {
      contents = readFileSync(absolute, "utf8");
    } catch {
      filesSkippedError += 1;
      continue;
    }
    const relativePath = path.relative(root, absolute).split(path.sep).join("/");
    const extracted = extractFromSource(api, relativePath, contents, {
      ...(options.minNodes === undefined ? {} : { minNodes: options.minNodes }),
    });
    for (const found of extracted.symbols) {
      symbols.push({
        file: found.file,
        symbol: found.symbol,
        kind: found.kind,
        line: found.line,
        startPos: found.startPos,
        endPos: found.endPos,
        nodeCount: found.nodeCount,
        gramIds: interner.intern(found.tokens, k),
      });
    }
    trivialSkipped += extracted.trivialSkipped;
  }

  return {
    symbols,
    stats: {
      filesScanned: files.length - filesSkippedError,
      symbolsExtracted: symbols.length,
      trivialSkipped,
      filesSkippedError,
    },
    gramCount: interner.size,
  };
}

/** Verifica se o alvo existe e e diretorio, sem lancar. */
export function isDirectory(candidate: string): boolean {
  try {
    return statSync(candidate).isDirectory();
  } catch {
    return false;
  }
}
