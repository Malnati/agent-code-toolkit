import { spawnSync } from "node:child_process";

const MANTIS_BIN = "__MANTIS_BIN__";

/**
 * Guardrail MANTIS para OpenCode.
 *
 * Executa o guard fail-closed antes de ferramentas de escrita/shell. O guard
 * prefere MCP estrutural em qualquer checkout e valida padrões nos opt-ins.
 */
export const MantisGuardPlugin = async ({ directory }) => ({
  "tool.execute.before": async (input, output) => {
    const payload = JSON.stringify({
      tool_name: input?.tool ?? "",
      tool_input: output?.args ?? {},
      cwd: directory,
    });
    const result = spawnSync("python3", ["-B", MANTIS_BIN, "--phase", "pre"], {
      input: payload,
      encoding: "utf8",
      timeout: 15000,
      cwd: directory,
    });
    if (result.error || result.status === null || ![0, 2].includes(result.status)) {
      throw new Error("[ERRO] Validação MANTIS indisponível. Próximo passo: confira a instalação com doctor antes de repetir.");
    }
    if (result.status === 2) {
      const mcpRedirect = result.stderr?.startsWith("[ERRO] A busca estrutural via shell");
      throw new Error(mcpRedirect
        ? "[ERRO] A busca estrutural via shell não foi executada. Próximo passo: invoque o MCP ast-grep ou confira o registro com mcp doctor."
        : "[ERRO] A operação não passou na validação MANTIS. Próximo passo: execute code-check no checkout e corrija os itens indicados.");
    }
  },
});
