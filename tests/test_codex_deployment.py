"""Offline tests of the VPS deployment record and managed policy."""

import os
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from unittest.mock import patch

from install import codex_deployment as deployment

INSTALL = Path(__file__).resolve().parents[1] / "install"
BASIC = "codex-vps"
DEV = "codex-vps-development"
MARKER = "<!-- codex-vps-development -->"
START = "<!-- BEGIN agent-code-toolkit -->"
END = "<!-- END agent-code-toolkit -->"
POLICY = (INSTALL / "assets/codex/development.md").read_text(encoding="utf-8").strip()
BLOCK = f"{START}\n# Toolkit\n{MARKER}\n{POLICY}\n{END}\n"
LEGACY = f"{START}\n# Toolkit\n{END}\n"


class DeploymentTests(unittest.TestCase):
    def fixture(self) -> tuple[Path, Path, Path]:
        prefix = Path(self.enterContext(tempfile.TemporaryDirectory()))
        return prefix, prefix / "AGENTS.md", prefix / "share/agent-code-toolkit/state/codex-deployment"

    def run_cli(self, prefix: Path, *args: str, expected: int = 0) -> str:
        with (
            patch.dict(os.environ, {"CODEX_HOME": str(prefix), "CODEX_VPS_DEPLOYMENT": BASIC}),
            redirect_stderr(StringIO()) as err,
            redirect_stdout(StringIO()) as out,
        ):
            self.assertEqual(deployment.main([str(prefix), *args]), expected, err.getvalue())
        self.assertNotIn("PRIVATE_FIXTURE", err.getvalue() + out.getvalue())
        if expected:
            self.assertIn("Próximo passo", err.getvalue())
        return out.getvalue().strip()

    def test_legacy_detection_is_read_only_and_ignores_external_text(self) -> None:
        prefix, rules_file, state = self.fixture()
        for body, name in ((LEGACY, BASIC), (BLOCK, DEV)):
            rules = f"{MARKER}\n{body}Operator instructions\n"
            _ = rules_file.write_text(rules)
            self.assertEqual(self.run_cli(prefix, "detect"), name)
            self.assertIn(name, self.run_cli(prefix, "check", name))
            self.assertFalse(state.exists())
            self.assertEqual(rules_file.read_text(), rules)

    def test_legacy_invalid_or_missing_block_cannot_select_basic(self) -> None:
        prefix, rules_file, state = self.fixture()
        _ = self.run_cli(prefix, "detect", expected=1)
        for body in ("PRIVATE_FIXTURE", END + START, START + END, LEGACY * 2,
                     BLOCK.replace("TDD", "PRIVATE_FIXTURE"), BLOCK.replace(MARKER, POLICY + MARKER)):
            _ = rules_file.write_text(body)
            _ = self.run_cli(prefix, "detect", expected=1)
            self.assertFalse(state.exists())

    def test_migration_and_explicit_return_to_basic(self) -> None:
        prefix, rules_file, state = self.fixture()
        for body, name in ((LEGACY, BASIC), (BLOCK, DEV), (LEGACY, BASIC)):
            _ = rules_file.write_text(body)
            _ = self.run_cli(prefix, "save", name)
            self.assertEqual(state.read_text(), name + "\n")
            self.assertEqual(self.run_cli(prefix, "detect"), name)
            self.assertIn(name, self.run_cli(prefix, "check", name))

    def test_missing_or_corrupted_policy_cannot_pass_or_replace_state(self) -> None:
        prefix, rules_file, state = self.fixture()
        _ = rules_file.write_text(BLOCK)
        _ = self.run_cli(prefix, "save", DEV)
        for body in (LEGACY, BLOCK.replace("TDD", "PRIVATE_FIXTURE"), BLOCK * 2,
                     BLOCK.replace(END, ""), BLOCK.replace(MARKER, ""), LEGACY + MARKER + POLICY):
            with self.subTest(length=len(body)):
                _ = rules_file.write_text(body)
                self.assertEqual(self.run_cli(prefix, "detect"), DEV)
                _ = self.run_cli(prefix, "check", DEV, expected=1)
                _ = self.run_cli(prefix, "save", DEV, expected=1)
                self.assertEqual(state.read_text(), DEV + "\n")
                self.assertEqual(rules_file.read_text(), body)

    def test_state_directory_must_not_redirect_writes(self) -> None:
        prefix, rules_file, state = self.fixture()
        _ = rules_file.write_text(BLOCK)
        state.parent.parent.mkdir(parents=True)
        state.parent.symlink_to(prefix, target_is_directory=True)
        _ = self.run_cli(prefix, "save", DEV, expected=1)
        _ = self.run_cli(prefix, "detect", expected=1)
        self.assertFalse((prefix / state.name).exists())

    def test_invalid_state_mismatched_target_and_symlinks_fail_closed(self) -> None:
        prefix, rules_file, state = self.fixture()
        _ = rules_file.write_text(BLOCK)
        _ = self.run_cli(prefix, "save", DEV)
        _ = self.run_cli(prefix, "check", BASIC, expected=1)
        for bad in ("PRIVATE_FIXTURE", "", DEV + "\n" + BASIC):
            _ = state.write_text(bad)
            _ = self.run_cli(prefix, "detect", expected=1)
            _ = self.run_cli(prefix, "check", DEV, expected=1)
        state.unlink()
        state.symlink_to(rules_file)
        _ = self.run_cli(prefix, "detect", expected=1)
        _ = self.run_cli(prefix, "save", DEV, expected=1)
        self.assertEqual(rules_file.read_text(), BLOCK)


if __name__ == "__main__":
    _ = unittest.main()
