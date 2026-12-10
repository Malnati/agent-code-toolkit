"""Unit tests for install/codex-doctor.py using isolated mocks and temp dirs."""
from __future__ import annotations

import os
import runpy
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from unittest.mock import MagicMock, patch

ROOT = Path(__file__).resolve().parents[1]
INSTALL = ROOT / "install"


class CodexDoctorTests(unittest.TestCase):
    def setUp(self) -> None:
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.home = Path(temporary.name).resolve()
        self.prefix = self.home / "prefix"
        self.codex = self.home / ".codex"
        self.codex.mkdir()
        (self.codex / "config.toml").write_text(
            "allow_login_shell = false\n[features]\nhooks = true\n",
            encoding="utf-8",
        )
        (self.codex / ".ls-lint.yml").write_text("ls: {}\n", encoding="utf-8")
        (self.codex / "AGENTS.md").write_text("# Codex\n", encoding="utf-8")
        with patch.object(sys, "path", [str(INSTALL), *sys.path]):
            self.mod = runpy.run_path(str(INSTALL / "codex-doctor.py"))
        self.verify_hooks = self.mod["verify_hooks"]
        self.verify_mcp = self.mod["verify_mcp"]
        self.main = self.mod["main"]

    def _hook_entries(self, *, trust_status: str = "trusted", enabled: bool = True, include_stop: bool = True):
        guard = str(self.prefix / "bin/mantis-guard")
        doctor = str(self.prefix / "bin/toolkit-doctor")
        phases = [("preToolUse", "pre"), ("postToolUse", "post")]
        if include_stop:
            phases.append(("stop", "stop"))
        return {
            "data": [{
                "hooks": [
                    {
                        "eventName": event,
                        "sourcePath": str(self.codex / "hooks.json"),
                        "command": f"{guard} --phase {phase} --format codex --restricted-shell {doctor}",
                        "matcher": "",
                        "async": False,
                        "enabled": enabled,
                        "trustStatus": trust_status,
                        "key": f"hook-{phase}",
                        "currentHash": f"sha256:{phase}",
                    }
                    for event, phase in phases
                ]
            }]
        }

    def test_verify_hooks_succeeds_and_trusts_untrusted_when_requested(self) -> None:
        responses = [
            ({}, self._hook_entries()),
            ({}, self._hook_entries(trust_status="untrusted", enabled=False), {"status": "ok"}),
        ]
        for trust, seq in ((False, responses[0]), (True, responses[1])):
            with (
                self.subTest(trust=trust),
                patch("shutil.which", return_value="/usr/local/bin/codex"),
                patch("subprocess.Popen", return_value=MagicMock()),
                patch.dict(self.verify_hooks.__globals__, {"rpc": MagicMock(side_effect=list(seq))}) as rpc_mock,
            ):
                self.verify_hooks(self.prefix, self.codex, trust=trust)
                self.assertEqual(rpc_mock["rpc"].call_count, len(seq))

    def test_verify_hooks_rejects_missing_binary_missing_hook_and_untrusted_hook(self) -> None:
        with patch("shutil.which", return_value=None):
            with self.assertRaises(OSError):
                self.verify_hooks(self.prefix, self.codex, trust=False)

        for listing, trust, label in (
            (self._hook_entries(include_stop=False), False, "missing-stop"),
            (self._hook_entries(trust_status="untrusted", enabled=False), False, "untrusted"),
            (self._hook_entries(trust_status="untrusted", enabled=False), True, "batch-write-fail"),
        ):
            seq = [{}, listing] + ([{"status": "error"}] if label == "batch-write-fail" else [])
            with (
                self.subTest(label=label),
                patch("shutil.which", return_value="/usr/local/bin/codex"),
                patch("subprocess.Popen", return_value=MagicMock()),
                patch.dict(self.verify_hooks.__globals__, {"rpc": MagicMock(side_effect=seq)}),
            ):
                with self.assertRaises(ValueError):
                    self.verify_hooks(self.prefix, self.codex, trust=trust)

    def test_verify_mcp_reports_both_services_and_summarizes_failures(self) -> None:
        cases = (
            (None, None, [{"name": "find_code"}, {"name": "find_symbol"}], True, ()),
            (OSError("PRIVATE_FIXTURE"), None, [{"name": "find_code"}, {"name": "find_symbol"}], False, ("ast-grep",)),
            (None, OSError("PRIVATE_FIXTURE"), [{"name": "find_code"}, {"name": "find_symbol"}], False, ("serena",)),
            (None, None, [{"name": "find_code"}, {"name": "execute_shell_command"}], False, ("ast-grep", "serena")),
        )
        for ast_fail, serena_fail, tools, ready, failed in cases:
            with (
                self.subTest(failed=failed),
                patch("subprocess.Popen", side_effect=[ast_fail or MagicMock(), serena_fail or MagicMock()]) as launch,
                patch.dict(self.verify_mcp.__globals__, {"rpc": lambda *_: {"tools": tools}}),
                redirect_stdout(StringIO()) as stdout,
            ):
                self.assertEqual(self.verify_mcp(self.prefix), ready)
                self.assertEqual(launch.call_count, 2)
                for name in ("ast-grep", "serena"):
                    expected = "[ERRO]" if name in failed else "[INFORMAÇÃO]"
                    self.assertIn(f"{expected} MCP {name}", stdout.getvalue())
                self.assertNotIn("PRIVATE_FIXTURE", stdout.getvalue())

    def test_main_validates_arguments_policies_and_combined_status(self) -> None:
        stdout, stderr = StringIO(), StringIO()
        with redirect_stdout(stdout), redirect_stderr(stderr):
            self.assertEqual(self.main([]), 2)
            self.assertEqual(self.main([str(self.prefix), "--unexpected"]), 2)
        self.assertIn("Próximo passo:", stderr.getvalue())

        with (
            patch("pathlib.Path.home", return_value=self.home),
            patch.dict(os.environ, {"CODEX_HOME": str(self.codex)}, clear=False),
            patch.dict(self.main.__globals__, {"verify_hooks": MagicMock(), "verify_mcp": MagicMock(return_value=True)}),
            redirect_stdout(StringIO()) as out,
            redirect_stderr(StringIO()) as err,
        ):
            self.assertEqual(self.main([str(self.prefix)]), 0)
            self.assertIn("Hooks restritos", out.getvalue())
            self.assertEqual(err.getvalue(), "")

        (self.codex / "config.toml").write_text("allow_login_shell = true\n[features]\nhooks = true\n", encoding="utf-8")
        with (
            patch("pathlib.Path.home", return_value=self.home),
            patch.dict(os.environ, {"CODEX_HOME": str(self.codex)}, clear=False),
            patch.dict(self.main.__globals__, {"verify_hooks": MagicMock(), "verify_mcp": MagicMock(return_value=True)}),
            redirect_stdout(StringIO()),
            redirect_stderr(StringIO()) as err,
        ):
            self.assertEqual(self.main([str(self.prefix)]), 1)
            self.assertIn("Hooks ou políticas Codex indisponíveis", err.getvalue())

        (self.codex / "config.toml").write_text("allow_login_shell = false\n[features]\nhooks = true\n", encoding="utf-8")
        (self.codex / "AGENTS.md").unlink()
        with (
            patch("pathlib.Path.home", return_value=self.home),
            patch.dict(os.environ, {"CODEX_HOME": str(self.codex)}, clear=False),
            patch.dict(self.main.__globals__, {"verify_hooks": MagicMock(), "verify_mcp": MagicMock(return_value=True)}),
            redirect_stdout(StringIO()),
            redirect_stderr(StringIO()) as err,
        ):
            self.assertEqual(self.main([str(self.prefix)]), 1)
            self.assertIn("Próximo passo:", err.getvalue())


if __name__ == "__main__":
    unittest.main()
