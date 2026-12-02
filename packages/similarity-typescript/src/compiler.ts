/**
 * Resolucao da TypeScript Compiler API.
 *
 * O analisador depende apenas do pacote `typescript`. Ele e procurado primeiro
 * na resolucao normal de modulos (node_modules local do pacote) e, se faltar,
 * nas instalacoes globais conhecidas do npm. Nao achando nenhuma, a falha e
 * fechada e diz exatamente o que executar.
 */
import { createRequire } from "node:module";
import { existsSync } from "node:fs";
import path from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";
import type typescriptNamespace from "typescript";

export type TypeScriptApi = typeof typescriptNamespace;

const PACKAGE_ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");

/** Prefixos globais de npm mais comuns no macOS e no Linux. */
const GLOBAL_PREFIXES: readonly string[] = [
  "/opt/homebrew/lib/node_modules",
  "/usr/local/lib/node_modules",
  "/usr/lib/node_modules",
];

function unwrap(moduleNamespace: unknown): TypeScriptApi {
  const candidate = moduleNamespace as { default?: unknown };
  const resolved = candidate.default ?? moduleNamespace;
  return resolved as TypeScriptApi;
}

function globalCandidates(): string[] {
  const prefixes = [...GLOBAL_PREFIXES];
  const npmPrefix = process.env["npm_config_prefix"];
  if (npmPrefix) {
    prefixes.unshift(path.join(npmPrefix, "lib", "node_modules"));
  }
  return prefixes.map((prefix) => path.join(prefix, "typescript", "lib", "typescript.js"));
}

/**
 * Carrega a Compiler API. Lanca `Error` com diagnostico acionavel quando o
 * pacote `typescript` nao esta disponivel por nenhuma das rotas.
 */
export async function loadTypeScript(): Promise<TypeScriptApi> {
  try {
    return unwrap(await import("typescript"));
  } catch {
    // Resolucao normal falhou: tenta as instalacoes globais conhecidas.
  }

  const require = createRequire(import.meta.url);
  for (const candidate of globalCandidates()) {
    if (!existsSync(candidate)) {
      continue;
    }
    try {
      return unwrap(require(candidate));
    } catch {
      // Candidato invalido: segue para o proximo.
    }
  }

  const localInstall = `npm install --prefix ${PACKAGE_ROOT}`;
  throw new Error(
    [
      "ERRO: o pacote typescript nao foi encontrado.",
      `Observado: sem node_modules/typescript em ${PACKAGE_ROOT} e sem instalacao global em ${GLOBAL_PREFIXES.join(", ")}.`,
      `Proximo passo: instale a dependencia com ${localInstall} (ou npm install -g typescript@5.3.3) e reexecute ts-ast-similarity.`,
    ].join("\n"),
  );
}

/** Caminho do pacote, usado nas mensagens de diagnostico da CLI. */
export function packageRoot(): string {
  return PACKAGE_ROOT;
}

/** URL de arquivo para `import()` dinamico, mantida para testes. */
export function toImportUrl(filePath: string): string {
  return pathToFileURL(filePath).href;
}
