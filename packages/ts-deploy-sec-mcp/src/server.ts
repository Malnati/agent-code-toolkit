import {Server} from "@modelcontextprotocol/sdk/server/index.js";
import {StdioServerTransport} from "@modelcontextprotocol/sdk/server/stdio.js";
import {CallToolRequestSchema, ListToolsRequestSchema} from "@modelcontextprotocol/sdk/types.js";
import {DeploymentGate, evaluate, tools} from "./gate.ts";
import {loadPlan, scannerSession} from "./scanners.ts";

const blocked = {gate_passed: false, status: "incomplete"};

function advice(result: {gate_passed: boolean; status: string}, pending?: "busy" | "limit") {
  if (pending === "busy")
    return "[AVISO] Uma verificação está em andamento. Próximo passo: aguarde o recibo da chamada atual antes de tentar novamente.";
  if (pending === "limit")
    return "[AVISO] Limite de chamadas atingido. Próximo passo: abra outra sessão antes de iniciar a próxima verificação.";
  if (result.status === "rejected")
    return "[ERRO] Chamada recusada. Próximo passo: selecione uma ferramenta válida e envie um objeto de parâmetros vazio.";
  if (result.gate_passed)
    return "[LOG] Verificação concluída. Próximo passo: confira o recibo e confirme o gate independente no CI.";
  if (result.status === "incomplete")
    return "[ERRO] Verificação incompleta. Próximo passo: confira o plano, as bases offline e o diretório de artefatos.";
  return "[ERRO] Verificação bloqueada. Próximo passo: corrija as verificações indicadas no recibo antes de repetir.";
}

async function run(name: string, args: unknown, signal?: AbortSignal) {
  if (!args || typeof args !== "object" || Array.isArray(args) || Object.keys(args).length !== 0 ||
    !(tools as readonly string[]).includes(name)) return {gate_passed: false, status: "rejected"};
  try {
    const session = scannerSession(loadPlan());
    const result = await new DeploymentGate(session.inspect).call(name, args, signal);
    return session.finish(result);
  } catch { return blocked; }
}

const descriptions = [
  "Check strict TypeScript types, type-aware Oxlint and ESLint Security.",
  "Run local intra-file SAST rules.",
  "Scan files and, if required by CI policy, trusted Git history.",
  "Verify offline dependency advisories, licenses and SBOM policy.",
  "Verify infrastructure definitions and the approved image archive.",
  "Rerun all mandatory checks for the CI-selected release. No caller-provided reports.",
];

if (process.argv[2] === "--ci" && process.argv.length === 3) {
  const result = await run(evaluate, {});
  console.log(JSON.stringify(result));
  console.error(advice(result));
  process.exitCode = result.gate_passed === true ? 0 : 1;
} else if (process.argv.length === 2) {
  const server = new Server({name: "ts-deploy-sec-mcp", version: "0.1.0"}, {capabilities: {tools: {}}});
  let busy = false;
  let calls = 0;
  server.setRequestHandler(ListToolsRequestSchema, async () => ({
    tools: tools.map((name, index) => ({
      name, description: descriptions[index],
      inputSchema: {type: "object", properties: {}, additionalProperties: false},
      outputSchema: {type: "object", properties: {gate_passed: {type: "boolean"}, status: {type: "string"}},
        required: ["gate_passed", "status"]},
    })),
  }));
  server.setRequestHandler(CallToolRequestSchema, async (request, {signal}) => {
    let result = blocked;
    const pending = busy ? "busy" : calls >= 12 ? "limit" : undefined;
    if (!pending) {
      calls++;
      busy = true;
      try { result = await run(request.params.name, request.params.arguments ?? {}, signal); }
      finally { busy = false; }
    }
    return {
      structuredContent: result,
      content: [{type: "text", text: JSON.stringify(result)}, {type: "text", text: advice(result, pending)}],
    };
  });
  try {
    await server.connect(new StdioServerTransport());
  } catch {
    console.error(advice(blocked));
    process.exitCode = 2;
  }
} else {
  console.error("[ERRO] Modo inválido. Próximo passo: use --ci para o gate independente ou inicie sem argumentos para MCP.");
  process.exitCode = 2;
}
