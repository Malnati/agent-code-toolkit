/**
 * Reporter conciso para `node --test`, equivalente ao bloco
 * `concise-test-summary` das suites Python deste repositorio.
 *
 * Por padrao imprime somente o relatorio final: contagens, uma linha curta
 * por caso reprovado e `Proximo passo:`. Linha por teste e mensagem completa
 * de erro so com `OM_TEST_VERBOSE=1`.
 */
import process from "node:process";

interface ReporterEvent {
  readonly type: string;
  readonly data: {
    readonly name?: string;
    readonly skip?: boolean | string;
    readonly todo?: boolean | string;
    readonly details?: {
      readonly type?: string;
      readonly error?: unknown;
    };
  };
}

const SUITE_FILE = "ts-ast-similarity.test.ts";
const VERBOSE_HINT = `OM_TEST_VERBOSE=1 npm test --prefix ${process.cwd()}`;

function isVerbose(): boolean {
  return process.env["OM_TEST_VERBOSE"] === "1" || process.argv.includes("--verbose");
}

function firstLine(error: unknown): string {
  if (error instanceof Error) {
    const cause = (error as { cause?: unknown }).cause;
    const message = cause instanceof Error ? cause.message : error.message;
    return message.split("\n")[0]?.trim() ?? "falha sem mensagem";
  }
  return String(error).split("\n")[0]?.trim() ?? "falha sem mensagem";
}

export default async function* conciseReporter(source: AsyncIterable<ReporterEvent>): AsyncGenerator<string> {
  const verbose = isVerbose();
  const failures: string[] = [];
  let passed = 0;
  let failed = 0;
  let skipped = 0;
  let todo = 0;

  for await (const event of source) {
    const isSuite = event.data.details?.type === "suite";
    const name = event.data.name ?? "<sem nome>";

    if (event.type === "test:pass" && !isSuite) {
      if (event.data.skip !== undefined && event.data.skip !== false) {
        skipped += 1;
      } else if (event.data.todo !== undefined && event.data.todo !== false) {
        todo += 1;
      } else {
        passed += 1;
      }
      if (verbose) {
        yield `  ok   ${name}\n`;
      }
      continue;
    }

    if (event.type === "test:fail" && !isSuite) {
      failed += 1;
      failures.push(`${name}: ${firstLine(event.data.details?.error)}`);
      if (verbose) {
        yield `  FAIL ${name}\n`;
      }
      continue;
    }

    if (verbose && event.type === "test:stderr") {
      yield `  stderr ${name}\n`;
    }
  }

  const total = passed + failed + skipped + todo;
  const status = failed === 0 ? "PASS" : "FAIL";
  yield `${SUITE_FILE}: ${status} (${total} teste(s), ${failed} falha(s), ${skipped} ignorado(s), ${todo} pendente(s))\n`;

  if (failed === 0) {
    yield `Próximo passo: nada a corrigir nesta etapa; para o detalhe por teste rode ${VERBOSE_HINT}.\n`;
    return;
  }

  for (const failure of failures) {
    yield `  - ${failure}\n`;
  }
  yield `Próximo passo: corrija os casos listados acima e reexecute npm test; para o rastro completo rode ${VERBOSE_HINT}.\n`;
}
