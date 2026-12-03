"""Optional stdio contract: only mocked scanners, no network or deployment."""
import asyncio
from pathlib import Path
import sys
import unittest

try:
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client
except ImportError:
    ClientSession = None

PACKAGE = Path(__file__).resolve().parents[1] / "packages/py-deploy-sec-mcp"
FIXTURE = """
from gate import Gate, Plan
from server import serve
plan = Plan('r1', 'src', 'requirements.txt', 'deploy', False, False, False, True)
gate = Gate(plan, None)
gate.engines = lambda key: [
    dict(status='PASS', engine='fixture', blocking_count=0, rule_sample=[], artifact=None)
]
serve(gate)
"""


@unittest.skipIf(ClientSession is None, "install the pinned MCP SDK in a local venv")
class ProtocolTest(unittest.TestCase):
    def test_tools_and_receipts(self):
        asyncio.run(asyncio.wait_for(self.verify(), timeout=30))

    async def verify(self):
        params = StdioServerParameters(command=sys.executable, args=["-B", "-c", FIXTURE],
                                      cwd=PACKAGE)
        async with stdio_client(params) as (read, write), ClientSession(read, write) as session:
            await session.initialize()
            tools = {tool.name: tool for tool in (await session.list_tools()).tools}
            self.assertEqual(set(tools), {
                "scan_python_sast", "run_pysa_taint_audit", "audit_python_dependencies",
                "scan_release_secrets", "verify_deploy_iac", "evaluate_release_gate",
            })
            self.assertTrue(all(tool.outputSchema for tool in tools.values()))
            fake = {"release_version": "r1", "reports": ["0" * 32]}
            blocked = await session.call_tool("evaluate_release_gate", fake)
            self.assertEqual(blocked.structuredContent["verdict"], "BLOCK")
            self.assertIn("Próximo passo:", blocked.content[-1].text)
            wrong = await session.call_tool("scan_python_sast", {"subpath": ".."})
            self.assertEqual(wrong.structuredContent["status"], "BLOCK")
            wrong_type = await session.call_tool(
                "scan_python_sast", {"subpath": "src", "exclude_tests": "false"})
            self.assertTrue(wrong_type.isError)
            self.assertIn("Próximo passo:", wrong_type.content[-1].text)
            scans = {
                "scan_python_sast": {"subpath": "src"},
                "audit_python_dependencies": {"lockfile_path": "requirements.txt"},
                "scan_release_secrets": {},
                "verify_deploy_iac": {"iac_path": "deploy"},
            }
            receipts = []
            for name, args in scans.items():
                result = await session.call_tool(name, args)
                self.assertFalse(result.isError)
                receipts.append(result.structuredContent["report_id"])
            valid = await session.call_tool("evaluate_release_gate", {
                "release_version": "r1", "reports": receipts,
            })
            self.assertEqual(valid.structuredContent["verdict"], "PASS")
            self.assertIn("Próximo passo:", valid.content[-1].text)
