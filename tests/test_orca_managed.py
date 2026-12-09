"""Exercise the managed Orca CLI without executing the launcher."""

import os
import runpy
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from unittest.mock import MagicMock, patch

ROOT = Path(__file__).resolve().parents[1]
HOOK = ROOT / "packages/mantis-guard/hook"
SYSTEM_PATH = "/usr/bin:/bin"


class ManagedOrcaTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.home = Path(temporary.name).resolve()
        self.launcher = self.home / ".orca/cli/bin/orca"
        self.node = self.home / (".orca-remote/runtimes/node-" + "a" * 64 + "/bin/node")
        self.script = self.home / ".orca-remote/orcad-0.1.0+5ca49b14edbd/out/cli/index.js"
        for path in (self.launcher, self.node, self.script):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.touch()
        for name in (".orca", ".orca-remote"):
            (self.home / name).chmod(0o700)
        self.node.chmod(0o755)
        self.script.chmod(0o666)
        self.launcher.chmod(0o700)
        self.content = (
            "#!/usr/bin/env sh\nset -eu\n"
            f"export ORCA_USER_DATA_PATH='{self.home}/.orca'\n"
            "unset BUN_OPTIONS NODE_OPTIONS NODE_REPL_EXTERNAL_MODULE ELECTRON_RUN_AS_NODE\n"
            f"""exec '{self.node}' '{self.script}' "$@"\n"""
        )
        self.launcher.write_text(self.content, encoding="utf-8")
        with patch.object(sys, "path", [str(HOOK), str(ROOT / "install"), *sys.path]):
            self.resolve = runpy.run_path(str(HOOK / "orca_cli.py"))["resolve_orca_cli"]
            self.guard = runpy.run_path(str(HOOK / "mantis_repo_guard.py"))["_restricted_preflight"]
            doctor = runpy.run_path(str(ROOT / "install/codex-orca-doctor.py"))
            self.doctor = doctor["report_session_cli"]
            self.verify_mcp = doctor["verify_mcp"]
        home = patch("pathlib.Path.home", return_value=self.home)
        home.start()
        self.addCleanup(home.stop)

    def test_identifies_launcher_without_execution(self):
        with patch("subprocess.Popen") as launch:
            self.assertEqual(self.resolve(str(self.launcher), SYSTEM_PATH), (str(self.launcher), self.launcher))
        launch.assert_not_called()

    def test_rejects_changed_launcher_paths_and_owner(self):
        for content in (
            self.content + "exit 0\n",
            self.content.replace(str(self.node), "/usr/bin/node"),
            self.content.replace(str(self.script), str(self.home / "index.js")),
        ):
            self.launcher.write_text(content, encoding="utf-8")
            self.assertIsNone(self.resolve(str(self.launcher), SYSTEM_PATH))
        self.launcher.write_text(self.content, encoding="utf-8")
        with patch("shutil.which", side_effect=[str(self.launcher), str(self.home / "sh")]):
            self.assertIsNone(self.resolve(str(self.launcher), SYSTEM_PATH))
        with patch("os.geteuid", return_value=self.home.stat().st_uid + 1):
            self.assertIsNone(self.resolve(str(self.launcher), SYSTEM_PATH))
        self.script.unlink()
        self.script.symlink_to(self.node)
        self.assertIsNone(self.resolve(str(self.launcher), SYSTEM_PATH))
        self.assertIsNone(self.resolve("orca", str(self.launcher.parent)))
        self.assertIsNone(self.resolve(str(self.launcher), str(self.launcher.parent)))

    def test_hook_allows_literal_read_only_queries(self):
        doctor = self.home / "toolkit/bin/toolkit-doctor"
        commands = [
            (f"{self.launcher} status --json", True),
            (f"{self.launcher} repo list", True),
            ("orca status --json", False),
            (f"{self.launcher} worktree remove PRIVATE_FIXTURE", False),
            (f"{self.launcher} status && true", False),
            (f"{self.launcher} status --json --json", False),
        ]
        with (
            patch.dict(os.environ, {"ORCA_CLI_COMMAND": str(self.launcher),
                                    "TOOLKIT_HOOK_PATH": str(self.launcher.parent) + ":" + SYSTEM_PATH}),
            patch("subprocess.Popen") as launch,
        ):
            for command, allowed in commands:
                with self.subTest(command=command):
                    result = self.guard(
                        {"tool_name": "Bash", "tool_input": {"command": command}}, self.home, doctor,
                    )
                    self.assertEqual(result is None, allowed)
                    self.assertNotIn("PRIVATE_FIXTURE", result or "")
        launch.assert_not_called()

    def test_doctor_reports_selection_and_version_separately(self):
        cases = (
            ("1.4.299\n", None, True, "[INFORMAÇÃO]", "1.4.299"),
            ("PRIVATE_FIXTURE\n", None, False, "[AVISO]", "não comprovada"),
            ("", subprocess.TimeoutExpired(["PRIVATE_FIXTURE"], 5), False, "[AVISO]", "não comprovada"),
            ("", OSError("PRIVATE_FIXTURE"), False, "[AVISO]", "não comprovada"),
        )
        for output, error, ready, level, version in cases:
            with (
                self.subTest(error=type(error), output=output),
                patch("subprocess.check_output", return_value=output, side_effect=error) as command,
                redirect_stdout(StringIO()) as stdout,
            ):
                self.assertEqual(self.doctor(self.home, str(self.launcher), SYSTEM_PATH), ready)
                self.assertEqual(command.call_args.args[0], [str(self.launcher), "--version"])
                report = stdout.getvalue()
                self.assertIn(str(self.launcher), report)
                self.assertIn(level, report)
                self.assertIn(version, report)
                self.assertIn("Próximo passo:", report)
                self.assertNotIn("PRIVATE_FIXTURE", report)

        with patch("subprocess.check_output") as command, redirect_stdout(StringIO()) as stdout:
            self.assertFalse(self.doctor(self.home, "orca", str(self.launcher.parent)))
        command.assert_not_called()
        self.assertIn("consulta indisponível", stdout.getvalue())

    def test_mcp_reports_both_services_and_summarizes_failures(self):
        services = (
            (None, None, True, ()),
            (OSError("PRIVATE_FIXTURE"), None, False, ("ast-grep",)),
            (None, OSError("PRIVATE_FIXTURE"), False, ("serena",)),
        )
        for ast_fail, serena_fail, ready, failed in services:
            with (
                self.subTest(failed=failed),
                patch("subprocess.Popen", side_effect=[ast_fail or MagicMock(),
                                                      serena_fail or MagicMock()]) as launch,
                patch.dict(self.verify_mcp.__globals__, {"rpc": lambda *_: {
                    "tools": [{"name": "find_code"}, {"name": "find_symbol"}],
                }}),
                redirect_stdout(StringIO()) as stdout,
            ):
                self.assertEqual(self.verify_mcp(self.home), ready)
                self.assertEqual(launch.call_count, 2)
                for name in ("ast-grep", "serena"):
                    expected = "[ERRO]" if name in failed else "[INFORMAÇÃO]"
                    self.assertIn(f"{expected} MCP {name}", stdout.getvalue())
                self.assertNotIn("PRIVATE_FIXTURE", stdout.getvalue())


if __name__ == "__main__":
    unittest.main()
