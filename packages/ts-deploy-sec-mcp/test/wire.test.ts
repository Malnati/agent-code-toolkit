import {test} from "node:test";
import assert from "node:assert/strict";
import {Client} from "@modelcontextprotocol/sdk/client/index.js";
import {StdioClientTransport} from "@modelcontextprotocol/sdk/client/stdio.js";

test("SDK exposes six tools over stdio and refuses injected evidence", async () => {
  const client = new Client({name: "test-client", version: "1"});
  const transport = new StdioClientTransport({command: process.execPath, args: ["src/server.ts"], stderr: "pipe"});
  try {
    await client.connect(transport);
    const {tools} = await client.listTools();
    assert.equal(tools.length, 6);
    assert.ok(tools.every(tool => tool.inputSchema.additionalProperties === false));
    for (const args of [{reports: [], gate_passed: true}, {subpath: "../../etc"}]) {
      const result = await client.callTool({name: "evaluate_deployment_gate", arguments: args});
      assert.deepEqual(result.structuredContent, {gate_passed: false, status: "rejected"});
      assert.match(JSON.stringify(result.content), /Próximo passo:/);
    }
  } finally { await client.close(); }
});
