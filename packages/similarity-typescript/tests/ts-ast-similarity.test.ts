/**
 * Suite unitaria do ts-ast-similarity (node:test + node:assert/strict).
 *
 * Cobre extracao, canonicalizacao, pontuacao, relatorios particionados e
 * todos os caminhos de falha da CLI, em filesystem temporario, sem rede e
 * sem depender de nenhum repositorio real.
 */
import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { mkdirSync, mkdtempSync, readFileSync, rmSync, symlinkSync, writeFileSync } from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { after, before, describe, it } from "node:test";

import { loadTypeScript, type TypeScriptApi } from "../src/compiler.ts";
import { createNormalizer, LIT_TOKEN, TYPE_TOKEN, VAR_TOKEN } from "../src/normalizer.ts";
import { collectSourceFiles, extractFromSource, extractSymbols } from "../src/parser.ts";
import {
  buildGrams,
  byText,
  cascade,
  createGramInterner,
  DEFAULT_MAX_PAIRS,
  findSimilarPairs,
  jaccardIdsPct,
  jaccardPct,
  scoreSymbols,
  type ScorableSymbol,
} from "../src/scorer.ts";
import { writeReports } from "../src/reporter.ts";

const HERE = path.dirname(fileURLToPath(import.meta.url));
const CLI = path.join(HERE, "..", "src", "cli.ts");

let api: TypeScriptApi;
const sandboxes: string[] = [];

function sandbox(): string {
  const dir = mkdtempSync(path.join(os.tmpdir(), "ts-ast-similarity-"));
  sandboxes.push(dir);
  return dir;
}

function write(root: string, relative: string, contents: string): string {
  const absolute = path.join(root, relative);
  mkdirSync(path.dirname(absolute), { recursive: true });
  writeFileSync(absolute, contents, "utf8");
  return absolute;
}

function tokensOf(source: string, fileName = "sample.ts"): readonly string[] {
  const extracted = extractFromSource(api, fileName, source, { minNodes: 1 });
  const first = extracted.symbols[0];
  assert.ok(first, "esperado ao menos um simbolo extraido");
  return first.tokens;
}

/** Roda a CLI num processo separado e devolve status, stdout e stderr. */
function runCli(args: readonly string[]): { status: number; stdout: string; stderr: string } {
  try {
    const stdout = execFileSync(process.execPath, [CLI, ...args], {
      encoding: "utf8",
      stdio: ["ignore", "pipe", "pipe"],
    });
    return { status: 0, stdout, stderr: "" };
  } catch (error) {
    const failure = error as { status?: number; stdout?: string; stderr?: string };
    return {
      status: failure.status ?? 1,
      stdout: failure.stdout ?? "",
      stderr: failure.stderr ?? "",
    };
  }
}

before(async () => {
  api = await loadTypeScript();
});

after(() => {
  for (const dir of sandboxes) {
    rmSync(dir, { recursive: true, force: true });
  }
});

describe("compiler", () => {
  it("carrega a Compiler API com versao utilizavel", () => {
    assert.match(api.version, /^\d+\.\d+\.\d+/);
    assert.equal(typeof api.createSourceFile, "function");
  });
});

describe("normalizer", () => {
  it("troca identificadores por $VAR e literais por $LIT", () => {
    const tokens = tokensOf('function greet(nome: string) { const saudacao = "oi"; return saudacao + nome; }');
    assert.ok(tokens.includes(VAR_TOKEN), "esperado $VAR no fluxo");
    assert.ok(tokens.includes(LIT_TOKEN), "esperado $LIT no fluxo");
    assert.ok(!tokens.includes("greet"), "nome do simbolo nao deve vazar no fluxo");
    assert.ok(!tokens.includes("oi"), "valor literal nao deve vazar no fluxo");
  });

  it("colapsa tipos nomeados em $TYPE sem descer nos filhos", () => {
    const tokens = tokensOf("function save(input: PedidoDTO): ResultadoDTO { return input as ResultadoDTO; }");
    assert.ok(tokens.includes(TYPE_TOKEN), "esperado $TYPE no fluxo");
    assert.ok(!tokens.includes("PedidoDTO"), "nome do DTO nao deve vazar no fluxo");
  });

  it("preserva o operador binario para distinguir soma de comparacao", () => {
    const soma = tokensOf("function f(a: number, b: number) { return a + b; }");
    const comparacao = tokensOf("function f(a: number, b: number) { return a === b; }");
    assert.ok(soma.includes("PlusToken"));
    assert.ok(comparacao.includes("EqualsEqualsEqualsToken"));
    assert.notDeepEqual(soma, comparacao);
  });

  it("preserva o operador unario de prefixo e de sufixo", () => {
    const prefixo = tokensOf("function f(a: number) { let b = a; return -b; }");
    const sufixo = tokensOf("function f(a: number) { let b = a; b++; return b; }");
    assert.ok(prefixo.includes("MinusToken"));
    assert.ok(sufixo.includes("PlusPlusToken"));
  });

  it("preserva fluxo de controle, await e estrutura JSX", () => {
    const fluxo = tokensOf(
      "async function f(xs: number[]) { try { for (const x of xs) { if (x > 0) { await g(x); } } } catch (e) { return 0; } switch (xs.length) { case 1: break; default: break; } while (false) { break; } return 1; }",
    );
    for (const expected of [
      "TryStatement",
      "ForOfStatement",
      "IfStatement",
      "AwaitExpression",
      "SwitchStatement",
      "WhileStatement",
      "ReturnStatement",
      "CallExpression",
    ]) {
      assert.ok(fluxo.includes(expected), `esperado ${expected} preservado`);
    }

    const jsx = tokensOf("const Card = (p: Props) => <div className={p.cls}><span>{p.t}</span></div>;", "Card.tsx");
    assert.ok(jsx.includes("JsxElement"), "esperado JsxElement preservado");
    assert.ok(jsx.includes("JsxAttribute"), "esperado JsxAttribute preservado");
  });

  it("conta a raiz e cada no visitado", () => {
    const normalizer = createNormalizer(api);
    const source = api.createSourceFile("n.ts", "const a = 1;", api.ScriptTarget.Latest, true);
    const statement = source.statements[0];
    assert.ok(statement);
    const shape = normalizer.normalize(statement);
    assert.equal(shape.nodeCount, shape.tokens.filter((token) => token !== "PlusToken").length);
    assert.ok(shape.nodeCount >= 4);
  });
});

describe("parser", () => {
  it("extrai declaracao de funcao, metodo, classe, arrow e function expression", () => {
    const source = `
      export function processarPedido(p: PedidoDTO): number { let t = 0; for (const i of p.itens) { t += i.v; } return t; }
      export class Servico {
        calcular(p: PedidoDTO): number { let t = 0; for (const i of p.itens) { t += i.v; } return t; }
      }
      export const somarTudo = (p: PedidoDTO): number => { let t = 0; for (const i of p.itens) { t += i.v; } return t; };
      export const classico = function (p: PedidoDTO): number { let t = 0; for (const i of p.itens) { t += i.v; } return t; };
    `;
    const { symbols } = extractFromSource(api, "svc.ts", source);
    const byKind = new Map(symbols.map((s) => [s.symbol, s.kind]));
    assert.equal(byKind.get("processarPedido"), "FunctionDeclaration");
    assert.equal(byKind.get("Servico"), "ClassDeclaration");
    assert.equal(byKind.get("Servico.calcular"), "MethodDeclaration");
    assert.equal(byKind.get("somarTudo"), "ArrowFunction");
    assert.equal(byKind.get("classico"), "FunctionExpression");
  });

  it("extrai componente React e custom hook de arquivo .tsx", () => {
    const source = `
      export const useContador = (inicial: number) => { const [v, setV] = useState(inicial); const inc = () => setV(v + 1); return { v, inc }; };
      export const Painel = (props: PainelProps) => { const { v, inc } = useContador(props.inicial); return <button onClick={inc}>{v}</button>; };
    `;
    const { symbols } = extractFromSource(api, "Painel.tsx", source);
    const nomes = symbols.map((s) => s.symbol);
    assert.ok(nomes.includes("useContador"), `esperado useContador em ${nomes.join(", ")}`);
    assert.ok(nomes.includes("Painel"), `esperado Painel em ${nomes.join(", ")}`);
  });

  it("qualifica metodo com o nome da classe e reporta linha 1-based", () => {
    const source = "class A {\n  metodo(x: number): number {\n    let y = x;\n    for (const i of [1]) { y += i; }\n    return y;\n  }\n}\n";
    const { symbols } = extractFromSource(api, "a.ts", source);
    const metodo = symbols.find((s) => s.kind === "MethodDeclaration");
    assert.ok(metodo);
    assert.equal(metodo.symbol, "A.metodo");
    assert.equal(metodo.line, 2);
  });

  it("descarta simbolos triviais abaixo de --min-nodes", () => {
    const source = "export function id(x: number): number { return x; }";
    const trivial = extractFromSource(api, "t.ts", source, { minNodes: 500 });
    assert.equal(trivial.symbols.length, 0);
    assert.equal(trivial.trivialSkipped, 1);
    const incluido = extractFromSource(api, "t.ts", source, { minNodes: 1 });
    assert.equal(incluido.symbols.length, 1);
  });

  it("ignora .d.ts, diretorios padrao, testes e symlink", () => {
    const root = sandbox();
    write(root, "src/ok.ts", "export const a = 1;");
    write(root, "src/tipos.d.ts", "export declare const b: number;");
    write(root, "node_modules/pkg/index.ts", "export const c = 1;");
    write(root, "dist/bundle.ts", "export const d = 1;");
    write(root, ".report/ts-similarity/old.ts", "export const e = 1;");
    write(root, "coverage/x.ts", "export const f = 1;");
    write(root, ".turbo/y.ts", "export const g = 1;");
    write(root, ".vite/z.ts", "export const h = 1;");
    write(root, "src/__tests__/unit.ts", "export const i = 1;");
    write(root, "src/caso.test.ts", "export const j = 1;");
    write(root, "src/caso.spec.tsx", "export const k = 1;");
    const fora = sandbox();
    write(fora, "externo.ts", "export const l = 1;");
    symlinkSync(fora, path.join(root, "link"));

    const encontrados = collectSourceFiles(root).map((p) => path.relative(root, p).split(path.sep).join("/"));
    assert.deepEqual(encontrados, ["src/ok.ts"]);

    const comTestes = collectSourceFiles(root, { includeTests: true })
      .map((p) => path.relative(root, p).split(path.sep).join("/"))
      .sort();
    assert.deepEqual(comTestes, ["src/__tests__/unit.ts", "src/caso.spec.tsx", "src/caso.test.ts", "src/ok.ts"]);
  });

  it("honra --exclude adicional", () => {
    const root = sandbox();
    write(root, "src/a.ts", "export const a = 1;");
    write(root, "gerado/b.ts", "export const b = 1;");
    const encontrados = collectSourceFiles(root, { extraExcludes: ["gerado"] });
    assert.equal(encontrados.length, 1);
  });

  it("conta zero arquivos em diretorio sem TypeScript", () => {
    const root = sandbox();
    write(root, "leia.md", "# nada");
    const { symbols, stats } = extractSymbols(api, root);
    assert.equal(symbols.length, 0);
    assert.equal(stats.filesScanned, 0);
  });
});

describe("scorer", () => {
  const corpo = "{ let t = 0; for (const i of p.itens) { if (i.v > 0) { t += i.v; } } return t; }";

  it("pontua 100% para a mesma logica sobre DTOs diferentes", () => {
    const source = `
      export function somarPedido(p: PedidoDTO): number ${corpo}
      export function somarFatura(p: FaturaDTO): number ${corpo}
    `;
    const { symbols } = extractFromSource(api, "dto.ts", source);
    const pares = findSimilarPairs(symbols);
    const par = pares.find((p) => p.symbolA === "somarFatura" || p.symbolB === "somarFatura");
    assert.ok(par, "esperado par entre as duas funcoes");
    assert.equal(par.similarityPct, 100);
    assert.equal(par.kind, "FunctionDeclaration");
  });

  it("marca tipo cruzado quando os lados tem kinds diferentes", () => {
    const source = `
      export function somar(p: PedidoDTO): number ${corpo}
      export const somarArrow = (p: PedidoDTO): number => ${corpo};
    `;
    const { symbols } = extractFromSource(api, "cruzado.ts", source);
    const pares = findSimilarPairs(symbols, { threshold: 10 });
    const par = pares.find((p) => p.kind.includes("/"));
    assert.ok(par, `esperado par de kinds diferentes em ${pares.map((p) => p.kind).join(", ")}`);
    assert.match(par.kind, / \/ /);
  });

  it("fica abaixo do limiar quando o fluxo de controle difere", () => {
    const source = `
      export function laco(xs: number[]): number { let t = 0; for (const x of xs) { t += x; } return t; }
      export function recursivo(n: number): number { if (n <= 1) { return 1; } return n * recursivo(n - 1); }
    `;
    const { symbols } = extractFromSource(api, "dif.ts", source);
    const pares = findSimilarPairs(symbols, { threshold: 60 });
    assert.equal(pares.length, 0, `esperado nenhum par acima de 60% em ${JSON.stringify(pares)}`);
  });

  it("nao acusa classe como clone do proprio metodo", () => {
    const source = "class Unica {\n  metodo(p: DTO): number { let t = 0; for (const i of p.itens) { t += i.v; } return t; }\n}\n";
    const { symbols } = extractFromSource(api, "nested.ts", source);
    const pares = findSimilarPairs(symbols, { threshold: 1 });
    assert.equal(pares.length, 0, "classe e seu metodo nao formam par");
    const comAninhados = findSimilarPairs(symbols, { threshold: 1, includeNested: true });
    assert.ok(comAninhados.length >= 1, "com --include-nested o par aparece");
  });

  it("calcula Jaccard exato e k-grams com fallback", () => {
    assert.equal(jaccardPct(new Set(["a", "b"]), new Set(["a", "b"])), 100);
    assert.equal(jaccardPct(new Set(["a", "b"]), new Set(["b", "c"])), (1 / 3) * 100);
    assert.equal(jaccardPct(new Set(), new Set()), 0);
    assert.deepEqual([...buildGrams(["a", "b", "c", "d"], 3)], ["a>b>c", "b>c>d"]);
    assert.deepEqual([...buildGrams(["a", "b"], 3)], ["a>b"]);
    assert.deepEqual([...buildGrams([], 3)], []);
  });

  it("ordena do maior para o menor com desempate deterministico", () => {
    const source = `
      export function a(p: DTO): number ${corpo}
      export function b(p: DTO): number ${corpo}
      export function c(p: DTO): number { let t = 1; for (const i of p.itens) { if (i.v > 0) { t += i.v; } } return t * 2; }
    `;
    const { symbols } = extractFromSource(api, "ord.ts", source);
    const pares = findSimilarPairs(symbols, { threshold: 10 });
    for (let index = 1; index < pares.length; index += 1) {
      const anterior = pares[index - 1];
      const atual = pares[index];
      assert.ok(anterior && atual);
      assert.ok(anterior.similarityPct >= atual.similarityPct, "ordem decrescente violada");
    }
    const novamente = findSimilarPairs(symbols, { threshold: 10 });
    assert.deepEqual(pares, novamente, "mesma entrada deve produzir a mesma saida");
  });
});

describe("scorer em escala", () => {
  /** Simbolos sinteticos com conjuntos de gramas controlados. */
  function synthetic(count: number, tokensPerSymbol: number): ScorableSymbol[] {
    const symbols: ScorableSymbol[] = [];
    for (let index = 0; index < count; index += 1) {
      const tokens: string[] = [];
      for (let position = 0; position < tokensPerSymbol; position += 1) {
        tokens.push(`T${String((index + position) % 7)}`);
      }
      symbols.push({
        file: `f${String(index)}.ts`,
        symbol: `s${String(index)}`,
        kind: "FunctionDeclaration",
        line: 1,
        startPos: 0,
        endPos: 10,
        nodeCount: tokensPerSymbol,
        tokens,
      });
    }
    return symbols;
  }

  /** Referencia O(n^2) sem poda, para provar que a poda nao perde par. */
  function bruteForceTotal(symbols: readonly ScorableSymbol[], threshold: number, k: number): number {
    const grams = symbols.map((entry) => buildGrams(entry.tokens ?? [], k));
    let total = 0;
    for (let i = 0; i < symbols.length; i += 1) {
      for (let j = i + 1; j < symbols.length; j += 1) {
        const a = grams[i];
        const b = grams[j];
        if (a === undefined || b === undefined || a.size === 0 || b.size === 0) {
          continue;
        }
        if (jaccardPct(a, b) >= threshold) {
          total += 1;
        }
      }
    }
    return total;
  }

  it("interna gramas iguais no mesmo id e casa com o Jaccard de texto", () => {
    const interner = createGramInterner();
    const tokensA = ["A", "B", "C", "D"];
    const tokensB = ["A", "B", "C", "E"];
    const idsA = interner.intern(tokensA, 3);
    const idsB = interner.intern(tokensB, 3);
    assert.deepEqual([...interner.intern(tokensA, 3)], [...idsA], "mesmo fluxo deve dar os mesmos ids");
    assert.equal(jaccardIdsPct(idsA, idsB), jaccardPct(buildGrams(tokensA, 3), buildGrams(tokensB, 3)));
    assert.equal(jaccardIdsPct(new Int32Array(), idsB), 0);
  });

  it("a poda por tamanho nao perde nenhum par verdadeiro", () => {
    const symbols = synthetic(60, 12);
    for (const threshold of [20, 45, 60, 85]) {
      const scored = scoreSymbols(symbols, { threshold, k: 3, maxPairs: 100000 });
      assert.equal(
        scored.totalPairs,
        bruteForceTotal(symbols, threshold, 3),
        `contagem divergiu da referencia no limiar ${String(threshold)}`,
      );
    }
  });

  it("respeita o teto de retencao e mantem a contagem total exata", () => {
    const symbols = synthetic(40, 12);
    const completo = scoreSymbols(symbols, { threshold: 20, k: 3, maxPairs: 100000 });
    assert.ok(completo.totalPairs > 10, "fixture precisa gerar pares suficientes");
    assert.equal(completo.truncated, false);

    const limitado = scoreSymbols(symbols, { threshold: 20, k: 3, maxPairs: 5 });
    assert.equal(limitado.totalPairs, completo.totalPairs, "o total nao muda com o teto");
    assert.equal(limitado.pairs.length, 5);
    assert.equal(limitado.truncated, true);
    assert.deepEqual(
      limitado.pairs.map((pair) => pair.similarityPct),
      completo.pairs.slice(0, 5).map((pair) => pair.similarityPct),
      "os retidos devem ser os de maior similaridade",
    );
    assert.deepEqual(limitado.pairs, scoreSymbols(symbols, { threshold: 20, k: 3, maxPairs: 5 }).pairs);
  });

  it("expõe um teto padrão de pares", () => {
    assert.ok(Number.isInteger(DEFAULT_MAX_PAIRS) && DEFAULT_MAX_PAIRS > 0);
  });
});

describe("primitivas de ordenação", () => {
  it("byText ordena de forma estável e devolve 0 para iguais", () => {
    assert.equal(byText("a", "b"), -1);
    assert.equal(byText("b", "a"), 1);
    assert.equal(byText("a", "a"), 0);
  });

  it("cascade devolve o primeiro critério não-nulo", () => {
    assert.equal(cascade(0, 0, -3, 7), -3);
    assert.equal(cascade(5, -1), 5);
  });

  it("cascade devolve 0 quando todos os critérios empatam", () => {
    assert.equal(cascade(0, 0, 0), 0);
    assert.equal(cascade(), 0);
  });
});

describe("reporter", () => {
  it("grava os quatro artefatos com faixas separadas", () => {
    const root = sandbox();
    const outputDir = path.join(root, ".report", "ts-similarity");
    const source = `
      export function a(p: DTO): number { let t = 0; for (const i of p.itens) { if (i.v > 0) { t += i.v; } } return t; }
      export function b(p: OutroDTO): number { let t = 0; for (const i of p.itens) { if (i.v > 0) { t += i.v; } } return t; }
    `;
    const { symbols, trivialSkipped } = extractFromSource(api, "r.ts", source);
    const pairs = findSimilarPairs(symbols);
    const result = writeReports({
      target: root,
      outputDir,
      stats: { filesScanned: 1, symbolsExtracted: symbols.length, trivialSkipped, filesSkippedError: 0 },
      pairs,
      threshold: 60,
      minNodes: 15,
      k: 3,
      includeTests: false,
    });

    assert.deepEqual([...result.files], ["summary.md", "high_similarity.md", "medium_similarity.md", "full_report.json"]);
    const summary = readFileSync(path.join(outputDir, "summary.md"), "utf8");
    assert.match(summary, /# Relatório de Similaridade Estrutural TypeScript — Resumo/);
    assert.match(summary, /Top 20 Pares Mais Críticos/);
    assert.match(summary, /100\.0%/);

    const high = readFileSync(path.join(outputDir, "high_similarity.md"), "utf8");
    assert.match(high, /Alta Similaridade Estrutural \(85\.0% – 100\.0%\)/);
    assert.match(high, /nós/);

    const medium = readFileSync(path.join(outputDir, "medium_similarity.md"), "utf8");
    assert.match(medium, /Nenhum par encontrado nesta faixa\.|Total nesta faixa/);

    const payload = JSON.parse(readFileSync(path.join(outputDir, "full_report.json"), "utf8")) as {
      metadata: Record<string, unknown>;
      pairs: Array<Record<string, unknown>>;
    };
    assert.equal(payload.metadata["threshold"], 60);
    assert.equal(payload.metadata["highCount"], result.highCount);
    const first = payload.pairs[0];
    assert.ok(first);
    for (const key of [
      "fileA",
      "symbolA",
      "lineA",
      "nodesA",
      "fileB",
      "symbolB",
      "lineB",
      "nodesB",
      "similarityPct",
      "kind",
    ]) {
      assert.ok(key in first, `esperada a chave ${key} no full_report.json`);
    }
  });

  it("grava os quatro artefatos tambem com zero arquivos TypeScript", () => {
    const root = sandbox();
    const outputDir = path.join(root, ".report", "ts-similarity");
    const result = writeReports({
      target: root,
      outputDir,
      stats: { filesScanned: 0, symbolsExtracted: 0, trivialSkipped: 0, filesSkippedError: 0 },
      pairs: [],
      threshold: 60,
      minNodes: 15,
      k: 3,
      includeTests: false,
    });
    assert.equal(result.topPair, null);
    const summary = readFileSync(path.join(outputDir, "summary.md"), "utf8");
    assert.match(summary, /0 arquivos `\.ts`\/`\.tsx` encontrados/);
    for (const name of result.files) {
      assert.ok(readFileSync(path.join(outputDir, name), "utf8").length > 0, `${name} nao deve ficar vazio`);
    }
  });
});

describe("cli", () => {
  it("analisa um alvo real e grava em .report/ts-similarity por padrao", () => {
    const root = sandbox();
    const corpo = "{ let t = 0; for (const i of p.itens) { if (i.v > 0) { t += i.v; } } return t; }";
    write(root, "src/pedido.ts", `export function somarPedido(p: PedidoDTO): number ${corpo}`);
    write(root, "src/fatura.ts", `export function somarFatura(p: FaturaDTO): number ${corpo}`);

    const { status, stdout } = runCli(["--target", root]);
    assert.equal(status, 0, "CLI deve sair com 0");
    assert.match(stdout, /ts-ast-similarity: PASS \(2 arquivos, 2 símbolos, 1 pares >= 60\.0%/);
    assert.match(stdout, /topo=100\.0%/);

    const outputDir = path.join(root, ".report", "ts-similarity");
    for (const name of ["summary.md", "high_similarity.md", "medium_similarity.md", "full_report.json"]) {
      assert.ok(readFileSync(path.join(outputDir, name), "utf8").length > 0, `${name} deve existir`);
    }
  });

  it("aceita --output-dir, --json-summary e --include-tests", () => {
    const root = sandbox();
    const out = path.join(sandbox(), "relatorios");
    write(root, "src/a.ts", "export function f(x: number): number { let y = x; for (const i of [1]) { y += i; } return y; }");
    write(root, "src/a.test.ts", "export function g(x: number): number { let y = x; for (const i of [1]) { y += i; } return y; }");

    const semTestes = runCli(["--target", root, "--output-dir", out, "--json-summary"]);
    assert.equal(semTestes.status, 0);
    const semPayload = JSON.parse(semTestes.stdout) as { filesScanned: number; totalPairs: number };
    assert.equal(semPayload.filesScanned, 1);
    assert.equal(semPayload.totalPairs, 0);

    const comTestes = runCli(["--target", root, "--output-dir", out, "--json-summary", "--include-tests"]);
    assert.equal(comTestes.status, 0);
    const comPayload = JSON.parse(comTestes.stdout) as { filesScanned: number; totalPairs: number };
    assert.equal(comPayload.filesScanned, 2);
    assert.equal(comPayload.totalPairs, 1);
  });

  it("imprime ajuda com --help e sai com 0", () => {
    const { status, stdout } = runCli(["--help"]);
    assert.equal(status, 0);
    assert.match(stdout, /Uso:/);
    assert.match(stdout, /--include-tests/);
  });

  it("recusa alvo ausente, alvo inexistente e flag desconhecida com proximo passo", () => {
    const semTarget = runCli([]);
    assert.equal(semTarget.status, 2);
    assert.match(semTarget.stderr, /ERRO: --target é obrigatório/);
    assert.match(semTarget.stderr, /Próximo passo:/);

    const inexistente = runCli(["--target", path.join(sandbox(), "nao-existe")]);
    assert.equal(inexistente.status, 2);
    assert.match(inexistente.stderr, /ERRO: diretório alvo inexistente/);
    assert.match(inexistente.stderr, /Próximo passo:/);

    const desconhecida = runCli(["--target", sandbox(), "--nao-existe"]);
    assert.equal(desconhecida.status, 2);
    assert.match(desconhecida.stderr, /ERRO: argumento inválido/);
    assert.match(desconhecida.stderr, /Próximo passo:/);
  });

  it("valida faixa de --threshold, --min-nodes e --k", () => {
    const root = sandbox();
    const foraDaFaixa = runCli(["--target", root, "--threshold", "101"]);
    assert.equal(foraDaFaixa.status, 2);
    assert.match(foraDaFaixa.stderr, /--threshold fora da faixa permitida \[0, 100\]/);

    const naoNumero = runCli(["--target", root, "--threshold", "muito"]);
    assert.equal(naoNumero.status, 2);
    assert.match(naoNumero.stderr, /--threshold não é um número válido/);

    const minNodes = runCli(["--target", root, "--min-nodes", "0"]);
    assert.equal(minNodes.status, 2);
    assert.match(minNodes.stderr, /--min-nodes deve ser inteiro >= 1/);

    const kInvalido = runCli(["--target", root, "--k", "0"]);
    assert.equal(kInvalido.status, 2);
    assert.match(kInvalido.stderr, /--k deve ser inteiro >= 1/);
  });

  it("gera relatorio valido para alvo sem nenhum arquivo TypeScript", () => {
    const root = sandbox();
    write(root, "README.md", "# sem typescript");
    const { status, stdout } = runCli(["--target", root]);
    assert.equal(status, 0);
    assert.match(stdout, /0 arquivos, 0 símbolos, 0 pares/);
    const summary = readFileSync(path.join(root, ".report", "ts-similarity", "summary.md"), "utf8");
    assert.match(summary, /0 arquivos `\.ts`\/`\.tsx` encontrados/);
    JSON.parse(readFileSync(path.join(root, ".report", "ts-similarity", "full_report.json"), "utf8"));
  });
});
