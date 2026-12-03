"""Testes dos contratos do hook sem executar ferramentas do agente."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
GUARD = ROOT / "packages/mantis-guard/hook/mantis_repo_guard.py"
RENDER = ROOT / "install/render_config.py"


class HookTests(unittest.TestCase):
    def invoke(self, command, engine="codex"):
        with tempfile.TemporaryDirectory() as tmp:
            if engine == "antigravity":
                payload = {"toolCall": {"name": "run_command", "args": {"CommandLine": command}}}
            else:
                payload = {"tool_name": "Bash", "tool_input": {"command": command}}
            payload.update(cwd=tmp, lastUserInput="SECRET_FIXTURE")
            return subprocess.run(
                [sys.executable, "-B", str(GUARD), "--format", engine],
                input=json.dumps(payload), capture_output=True, text=True, check=False,
            )

    def test_ordinary_shell_is_not_redirected(self):
        for command in ("grep -n TODO example.py", "printf 'ast-grep is a tool'", "ast-grep --version"):
            with self.subTest(command=command):
                result = self.invoke(command)
                self.assertEqual(result.returncode, 0)
                self.assertEqual(json.loads(result.stdout), {})

    def test_direct_wrapped_and_chained_search_denied_without_echo(self):
        for command in (
            "ast-grep -p SECRET_FIXTURE .",
            "cd src && env FOO=1 /usr/bin/ast-grep -p SECRET_FIXTURE .",
            "rtk sg -p SECRET_FIXTURE .",
            "rg 'class $$$ARGS' .",
            "tree-sitter query SECRET_FIXTURE .",
            "ast-grep --version && sg run SECRET_FIXTURE",
        ):
            with self.subTest(command=command):
                result = self.invoke(command)
                denial = json.loads(result.stdout)["hookSpecificOutput"]
                self.assertEqual(denial["permissionDecision"], "deny")
                self.assertIn("ast-grep", denial["permissionDecisionReason"])
                self.assertIn("Próximo passo:", denial["permissionDecisionReason"])
                self.assertNotIn("SECRET_FIXTURE", result.stdout + result.stderr)

    def test_antigravity_allows_with_native_protocol(self):
        self.assertEqual(json.loads(self.invoke("npm test", "antigravity").stdout), {"decision": "allow"})

    def test_antigravity_malformed_and_structural_requests_denied(self):
        for command in ("sg -p SECRET_FIXTURE", None, "rg 'unclosed"):
            with self.subTest(command=command):
                result = self.invoke(command, "antigravity")
                self.assertEqual(result.returncode, 0)
                self.assertEqual(json.loads(result.stdout)["decision"], "deny")
                self.assertNotIn("SECRET_FIXTURE", result.stdout + result.stderr)


class AntigravityInstallerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.home = Path(self.temp.name)
        self.path = self.home / ".gemini/config/hooks.json"
        self.path.parent.mkdir(parents=True)

    def render(self, *flags):
        with patch.dict("os.environ", {"HOME": str(self.home)}):
            return subprocess.run(
                [sys.executable, "-B", str(RENDER), "--engine", "antigravity",
                 "--prefix", str(self.home / "prefix"), "--home", str(self.home), *flags],
                capture_output=True, text=True, check=False,
            )

    def test_merge_idempotence_then_uninstall(self):
        old = {"existing": {"enabled": False}}
        self.path.write_text(json.dumps(old))
        for _ in range(2):
            self.assertEqual(self.render().returncode, 0)
        body = json.loads(self.path.read_text())
        self.assertEqual(body["existing"], old["existing"])
        hook = body["agent-code-toolkit-mantis"]["PreToolUse"][0]["hooks"][0]["command"]
        self.assertIn("--format antigravity", hook)
        self.assertEqual(self.render("--uninstall").returncode, 0)
        self.assertEqual(json.loads(self.path.read_text()), old)

    def test_rejects_invalid_config_or_foreign_group_without_writes(self):
        for raw in ("[bad", '{"agent-code-toolkit-mantis":{"enabled":false}}'):
            with self.subTest(raw=raw):
                self.path.write_text(raw)
                result = self.render()
                self.assertEqual(result.returncode, 2)
                self.assertNotIn("Traceback", result.stderr)
                self.assertIn("Próximo passo:", result.stderr)
                self.assertEqual(self.path.read_text(), raw)

    def test_dry_run_does_not_write(self):
        self.assertEqual(self.render("--dry-run").returncode, 0)
        self.assertFalse(self.path.exists())


if __name__ == "__main__":
    from io import StringIO
    runner = unittest.TextTestRunner(stream=StringIO(), verbosity=0)
    result = runner.run(unittest.defaultTestLoader.loadTestsFromModule(sys.modules[__name__]))
    failures = ", ".join(test.id() for test, _ in result.failures + result.errors)
    if result.wasSuccessful():
        print(f"[LOG] {result.testsRun} testes passaram. Próximo passo: rode a suíte do toolkit.")
    else:
        print(f"[ERRO] Falhas: {failures}. Próximo passo: revise os contratos indicados.", file=sys.stderr)
    raise SystemExit(not result.wasSuccessful())
