import {Server} from "@modelcontextprotocol/sdk/server/index.js";
import {StdioServerTransport} from "@modelcontextprotocol/sdk/server/stdio.js";
import {CallToolRequestSchema, ListToolsRequestSchema} from "@modelcontextprotocol/sdk/types.js";
import {DeploymentGate, evaluate, tools} from "./gate.ts";
import {loadPlan, scannerSession} from "./scanners.ts";

const blocked = {gate_passed: false, status: "incomplete"};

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
    if (!busy && calls++ < 12) {
      busy = true;
      try { result = await run(request.params.name, request.params.arguments ?? {}, signal); }
      finally { busy = false; }
    }
    return {
      structuredContent: result,
      content: [{type: "text", text: JSON.stringify(result)}],
    };
  });
  await server.connect(new StdioServerTransport());
} else process.exitCode = 2;
