"""Real SDK stdio round trip; verification engine replaced by a fixture."""
import importlib.util
import sys
import unittest
from pathlib import Path

PACKAGE = Path(__file__).resolve().parents[1] / "packages/deploy-sec-mcp"


@unittest.skipUnless(importlib.util.find_spec("mcp"), "optional MCP SDK not installed")
class WireTests(unittest.IsolatedAsyncioTestCase):
    async def test_stdio_receipt_pipeline(self):
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client

        code = """
from server import make_server
from verifier import Gate
class Fixture:
    gate = Gate("fixture")
    def verify(self, check):
        return self.gate.record(check, [{"status": "PASS"}])
make_server(Fixture()).run(transport="stdio")
"""
        fixture = StdioServerParameters(command=sys.executable, args=["-c", code], cwd=str(PACKAGE))
        async with stdio_client(fixture) as (read, write):
            async with ClientSession(read, write) as client:
                await client.initialize()
                tools = {t.name for t in (await client.list_tools()).tools}
                self.assertEqual(tools, {
                    "evaluate_deployment_gate", "audit_candidate_image", "lint_container_definitions",
                    "scan_release_secrets", "validate_podman_quadlets", "verify_iac_and_scripts",
                })
                gate_name = "evaluate_deployment_gate"
                early = await client.call_tool(gate_name, {"release_id": "fixture", "reports": []})
                self.assertFalse(early.isError, early.content)
                self.assertIsNotNone(early.structuredContent, early.content)
                self.assertEqual(early.structuredContent["verdict"], "BLOCK")
                self.assertIn("Próximo passo:", early.content[-1].text)
                bad = await client.call_tool(gate_name, {"release_id": "fixture", "reports": ["bad"]})
                self.assertTrue(bad.isError)
                self.assertIn("Próximo passo:", bad.content[-1].text)
                ids = []
                for tool in sorted(tools - {gate_name}):
                    result = await client.call_tool(tool, {})
                    self.assertFalse(result.isError)
                    ids.append(result.structuredContent["report_id"])
                done = await client.call_tool(gate_name, {"release_id": "fixture", "reports": ids})
                self.assertEqual(done.structuredContent["verdict"], "PASS")
                self.assertIn("Próximo passo:", done.content[-1].text)
