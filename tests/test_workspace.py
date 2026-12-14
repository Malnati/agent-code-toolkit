"""Workspace deployment and read-only MANTIS checks."""
import json
import os
import runpy
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]


class WorkspaceTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.base = Path(temporary.name).resolve()
        self.prefix = self.base / "prefix"
        self.workspaces = self.base / "workspaces"
        self.workspaces.mkdir()
        self.workspace = runpy.run_path(str(ROOT / "install/codex-workspace.py"))
        self.checkout = self.make_checkout("alias")
        self.target = self.checkout / "docs/team/draft"
        self.target.mkdir(parents=True)
        self.file = self.target / "sample.md"
        self.file.write_text("unchanged", encoding="utf-8")
        self.policy = self.checkout / ".ls-lint.yml"
        self.policy.write_text("ls:\n  .md: kebab-case\n", encoding="utf-8")
        self.relative = "docs/team/draft"
        self.path = f"{self.relative}/sample.md"
        self.git_origins = {self.checkout: b"https://user:" + b"PRIVATE_FIXTURE" + b"@github.com/example-org/sample-repo.git\0"}
        self.code = 0
        self.diagnostic = ""
        self.invoke(self.workspace["configure"], self.prefix, str(self.workspaces), "save")

    def make_checkout(self, name):
        checkout = self.workspaces / name
        (checkout / ".git").mkdir(parents=True)
        (checkout / ".git/index").write_bytes(b"index fixture")
        return checkout

    def invoke(self, operation, *args):
        with redirect_stdout(StringIO()) as output:
            status = operation(*args)
        report = output.getvalue()
        self.assertIn("Próximo passo:", report)
        self.assertNotIn("PRIVATE_FIXTURE", report)
        self.assertNotIn("Traceback", report)
        return status, report

    def run_command(self, command, **kwargs):
        if command[0] == "/usr/bin/git":
            checkout = Path(command[command.index("-C") + 1])
            self.assertEqual(kwargs["env"]["GIT_OPTIONAL_LOCKS"], "0")
            if "rev-parse" in command:
                return subprocess.CompletedProcess(command, 0, os.fsencode(checkout) + b"\n")
            remote = self.git_origins.get(checkout)
            return subprocess.CompletedProcess(command, 0 if remote else 1, remote or b"")
        self.assertEqual(command, [str(self.prefix / "bin/code-check"), "--hook-stdin", str(self.checkout)])
        self.assertEqual(json.loads(kwargs["input"]), [self.path])
        self.assertNotEqual(kwargs["cwd"], self.checkout)
        return subprocess.CompletedProcess(command, self.code, self.diagnostic.encode())

    def validate(self, slug="example-org/sample-repo", relative="docs/team/draft"):
        with patch("subprocess.run", side_effect=self.run_command) as command:
            result = self.invoke(self.workspace["validate"], self.prefix, slug, relative)
        return result, command

    def test_install_config_and_upgrade_preservation(self):
        config = self.workspace["config_path"](self.prefix)
        original = config.stat()
        self.assertEqual(config.read_text().strip(), str(self.workspaces))
        for mode in ("plan", "check", "save"):
            status, report = self.invoke(self.workspace["configure"], self.prefix, "", mode)
            self.assertEqual(status, 0)
            self.assertIn(str(self.workspaces), report)
        self.assertEqual(config.stat().st_mtime_ns, original.st_mtime_ns)
        first = self.base / "new-prefix"
        status, report = self.invoke(self.workspace["configure"], first, str(self.workspaces), "plan")
        self.assertEqual(status, 0)
        self.assertIn(str(self.workspaces), report)
        self.assertFalse(first.exists())

    def test_invalid_root_preserves_previous_config(self):
        for root in ("relative", str(self.base / "missing")):
            with self.subTest(root=root):
                status, _ = self.invoke(self.workspace["configure"], self.prefix, root, "save")
                self.assertEqual(status, 2)
        config = self.workspace["config_path"](self.prefix)
        self.assertEqual(config.read_text().strip(), str(self.workspaces))

    def test_inaccessible_root_and_symlinked_config(self):
        with patch("os.access", return_value=False):
            status, report = self.invoke(self.workspace["configure"], self.prefix, "", "check")
        self.assertEqual(status, 2)
        self.assertIn("inacessível", report)
        config = self.workspace["config_path"](self.prefix)
        config.unlink()
        config.symlink_to(self.file)
        status, _ = self.invoke(self.workspace["configure"], self.prefix, str(self.workspaces), "save")
        self.assertEqual(status, 2)
        self.assertEqual(self.file.read_text(), "unchanged")

    def test_validation_preserves_files_and_index(self):
        for slug, candidate in (("example-org/sample-repo", False), ("examplee-org/sample-repo", True)):
            with self.subTest(slug=slug):
                (status, report), command = self.validate(slug)
                self.assertEqual(status, 0)
                self.assertIn("example-org/sample-repo", report)
                self.assertEqual("candidato" in report, candidate)
                self.assertIn("validado, sem alterações necessárias", report)
                self.assertEqual(command.call_count, 3)
        self.assertEqual(self.file.read_text(), "unchanged")
        self.assertEqual((self.checkout / ".git/index").read_bytes(), b"index fixture")

    def test_ambiguous_or_unverifiable_identity(self):
        another = self.make_checkout("second")
        self.git_origins[another] = b"git@github.com:other-org/sample-repo.git\0"
        (status, report), command = self.validate("examplee-org/sample-repo", "docs//team/missing")
        self.assertEqual(status, 2)
        self.assertIn("[ERRO] Identidade do checkout ausente ou ambígua.", report)
        self.assertIn("slug correto", report)
        self.assertNotIn("Diretório solicitado", report)
        self.assertTrue(all(call.args[0][0] == "/usr/bin/git" for call in command.call_args_list))
        self.git_origins = {self.checkout: b"https://PRIVATE_FIXTURE@elsewhere.test/example-org/sample-repo.git\0"}
        (status, report), _ = self.validate()
        self.assertEqual(status, 2)
        self.assertIn("slug correto", report)

    def test_missing_directory_reports_canonical_checkout_and_requested_path(self):
        relative = "docs//team/missing"
        for slug in ("example-org/sample-repo", "examplee-org/sample-repo"):
            with self.subTest(slug=slug):
                (status, report), command = self.validate(slug, relative)
                self.assertEqual(status, 2)
                self.assertIn("[ERRO] Diretório solicitado indisponível", report)
                self.assertIn("example-org/sample-repo", report)
                self.assertIn(repr(relative), report)
                self.assertIn("confira o caminho relativo dentro do checkout localizado", report)
                self.assertNotIn("sessão", report)
                self.assertEqual(command.call_count, 2)

    def test_restricted_rules_follow_workspace_diagnostic_with_empty_registry(self):
        with patch.object(sys, "path", [str(ROOT / "install"), *sys.path]):
            render = runpy.run_path(str(ROOT / "install/render_config.py"))["_render_rules"]
        with patch.dict(os.environ, {"CODEX_HOME": "", "CODEX_RESTRICTED_PROFILE": "1"}):
            [rules] = render("codex", self.base, self.prefix, False, False)
        instructions = rules.read_text(encoding="utf-8")
        self.assertIn("siga o resultado de `toolkit-doctor --workspace`", instructions)
        self.assertIn("mantenha o repositório solicitado", instructions)
        self.assertIn("confira o caminho relativo dentro do checkout localizado", instructions)
        self.assertIn("sem pedir outra sessão", instructions)

    def test_escape_symlinks_empty_and_missing_policy(self):
        for relative in ("../elsewhere", str(self.target), ".git"):
            with self.subTest(relative=relative):
                (status, report), command = self.validate(relative=relative)
                self.assertEqual(status, 2)
                self.assertIn("fora do checkout", report)
                self.assertLess(command.call_count, 3)
        link = self.target / "link.md"
        link.symlink_to(self.file)
        for relative in (self.relative, f"{self.relative}/link.md"):
            (status, report), _ = self.validate(relative=relative)
            self.assertEqual(status, 2)
            self.assertIn("simbólico", report)
        link.unlink()
        self.file.unlink()
        (status, report), _ = self.validate()
        self.assertEqual(status, 2)
        self.assertIn("vazio", report)
        self.file.touch()
        self.policy.unlink()
        (status, report), _ = self.validate()
        self.assertEqual(status, 2)
        self.assertIn("política", report)

    def test_violations_and_invalid_validator_output(self):
        self.code = 1
        self.diagnostic = f"ls-lint {self.path}\n"
        (status, report), _ = self.validate()
        self.assertEqual(status, 1)
        self.assertIn(self.path, report)
        self.assertIn("sessão aberta no checkout", report)
        for code, diagnostic in ((1, "PRIVATE_FIXTURE\n"), (2, "ls-lint .\n"), (3, "")):
            with self.subTest(code=code):
                self.code, self.diagnostic = code, diagnostic
                (status, report), _ = self.validate()
                self.assertEqual(status, 2)
                self.assertIn("validador", report)

    def test_hook_accepts_only_exact_workspace_invocation(self):
        hook = ROOT / "packages/mantis-guard/hook"
        with patch.object(sys, "path", [str(hook), *sys.path]):
            guard = runpy.run_path(str(hook / "mantis_repo_guard.py"))["_restricted_preflight"]
        doctor = self.prefix / "bin/toolkit-doctor"
        command = f"{doctor} --workspace example-org/sample-repo --path {self.relative}"
        with patch.object(shutil, "which", return_value=str(doctor)), patch("subprocess.Popen") as launch:
            for invocation, expected in (
                (command, True),
                (command + " --verbose", False),
                (command + " && true", False),
                (command + " > /tmp/test", False),
                (command.replace("--path", "--path="), False),
                (command.replace("example-org/sample-repo", "-x"), False),
                (command.replace(str(doctor), "toolkit-doctor"), False),
            ):
                with self.subTest(invocation=invocation):
                    result = guard({"tool_name": "Bash", "tool_input": {"command": invocation}}, self.base, doctor)
                    self.assertEqual(result is None, expected)
        launch.assert_not_called()


if __name__ == "__main__":
    unittest.main()
