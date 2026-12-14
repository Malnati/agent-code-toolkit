"""Isolated contracts for the restricted Codex profile."""
import json
import os
import runpy
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
GUARD = ROOT / "packages/mantis-guard/hook/mantis_repo_guard.py"
INIT = ROOT / "bin/mantis-init"
RENDER = ROOT / "install/render_config.py"


class RestrictedValidationTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name).resolve()
        self.repo = self.home / "repo"
        self.repo.mkdir()
        self.git("init", "-q")
        (self.repo / ".ls-lint.yml").write_text("ls: {}\n", encoding="utf-8")
        (self.repo / "old.py").write_text("pass\n", encoding="utf-8")
        self.git("add", "--", ".ls-lint.yml", "old.py")
        self.git("-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid",
                 "-c", "commit.gpgsign=false", "commit", "-qm", "fixture")
        self.prefix = self.home / "prefix"
        self.check = self.prefix / "bin/code-check"
        self.check.parent.mkdir(parents=True)

    def git(self, *args):
        subprocess.run(["/usr/bin/git", *args], cwd=self.repo, capture_output=True, check=True)

    def checker(self, body):
        self.check.write_text("#!/bin/sh\n" + body, encoding="utf-8")
        self.check.chmod(0o700)

    def hook(self, phase, **fields):
        proc = subprocess.run(
            [sys.executable, "-B", str(GUARD), "--format", "codex", "--phase", phase,
             "--restricted-shell", str(self.prefix / "bin/toolkit-doctor")],
            input=json.dumps({"cwd": str(self.repo), **fields}), capture_output=True, text=True, check=True,
        )
        self.assertEqual(proc.stderr, "")
        self.assertNotIn(str(self.home), proc.stdout)
        self.assertNotIn("PRIVATE_FIXTURE", proc.stdout)
        return json.loads(proc.stdout)

    def apply(self, phase, directive):
        return self.hook(phase, tool_name="apply_patch",
                         tool_input={"command": f"*** Begin Patch\n{directive}\n*** End Patch"})

    def test_pre_preserves_destination_guards_but_defers_naming(self):
        self.assertEqual(self.apply("pre", "*** Add File: Invalid.py\n+PRIVATE_FIXTURE"), {})
        for directive in ("*** Delete File: ../outside.py",
                          "*** Update File: old.py\n*** Move to: .git/config",
                          f"*** Add File: {self.check}\n+PRIVATE_FIXTURE"):
            self.assertEqual(
                self.apply("pre", directive)["hookSpecificOutput"]["permissionDecision"], "deny",
            )

    def test_post_success_finding_and_incomplete(self):
        args = "*** Add File: Invalid.py\n+PRIVATE_FIXTURE"
        (self.repo / "Invalid.py").write_text("PRIVATE_FIXTURE", encoding="utf-8")
        self.checker("exit 0\n")
        self.assertEqual(self.apply("post", args), {})
        self.checker("printf '%s\\n' 'ls-lint Invalid.py'; exit 1\n")
        self.assertIn("ls-lint", self.apply("post", args)["systemMessage"])
        self.checker("printf '%s\\n' PRIVATE_FIXTURE; exit 7\n")
        self.assertIn("incompleta", self.apply("post", args)["systemMessage"])
        self.check.unlink()
        self.assertIn("incompleta", self.apply("post", args)["systemMessage"])

    def test_stop_observes_rename_deletion_and_unattributed_edits_once(self):
        (self.repo / "old.py").rename(self.repo / "New.py")
        self.git("add", "-A")
        self.checker(
            'case " $* " in *" New.py old.py "*) '
            "printf '%s\\n' 'ls-lint New.py'; exit 1 ;; esac\nexit 7\n"
        )
        first = self.hook("stop", stop_hook_active=False)
        self.assertEqual(first["decision"], "block")
        self.assertIn("New.py", first["reason"])
        continued = self.hook("stop", stop_hook_active=True)
        self.assertNotIn("decision", continued)
        self.assertIn("New.py", continued["systemMessage"])
        self.checker("exit 0\n")
        self.assertEqual(self.hook("stop", stop_hook_active=False), {})


    def test_stop_observes_unstaged_file_and_deleted_policy(self):
        (self.repo / "old.py").write_text("raise RuntimeError\n", encoding="utf-8")
        self.checker('case " $* " in *" old.py "*) exit 0 ;; esac\nexit 7\n')
        self.assertEqual(self.hook("stop", stop_hook_active=False), {})
        (self.repo / ".ls-lint.yml").unlink()
        self.git("add", "-u", "--", ".ls-lint.yml")
        self.checker("printf '%s\\n' 'ls-lint .'; exit 2\n")
        self.assertIn("incompleta", self.hook("stop", stop_hook_active=False)["reason"])


class CheckerTests(unittest.TestCase):
    @unittest.skipUnless(all(shutil.which(tool) for tool in ("ls-lint", "ruff", "ast-grep")),
                         "requires the pinned checker tools")
    def test_real_diagnostics_distinguish_findings_from_analyzer_failure(self):
        with tempfile.TemporaryDirectory() as directory:
            repo = Path(directory).resolve()
            subprocess.run([str(INIT), directory], capture_output=True, check=True)
            destination = "src/modules/example/_template.py"
            cmd = [sys.executable, str(ROOT / "bin/code-check"), "--hook", directory, "--", destination]
            good = subprocess.run(cmd, capture_output=True, text=True, check=True)
            self.assertEqual(good.stdout, "")
            for content, expected in (
                ("import os\n", f"ruff:F401 {destination}"),
                ("print('PRIVATE_FIXTURE')\n", f"ast-grep:no-raw-print-in-modules {destination}"),
            ):
                (repo / destination).write_text(content, encoding="utf-8")
                result = subprocess.run(cmd, capture_output=True, text=True, check=False)
                self.assertEqual(result.returncode, 1)
                self.assertIn(expected, result.stdout)
                self.assertNotIn("PRIVATE_FIXTURE", result.stdout + result.stderr)
            (repo / ".ls-lint.yml").write_text("ls: invalid\n", encoding="utf-8")
            broken = subprocess.run(cmd, capture_output=True, text=True, check=False)
            self.assertEqual(broken.returncode, 2)
            self.assertIn("ls-lint .", broken.stdout)

    def test_safe_snapshot_and_verifier_failures(self):
        with tempfile.TemporaryDirectory() as directory:
            repo = Path(directory).resolve()
            (repo / ".ls-lint.yml").write_text("ls: {}\n", encoding="utf-8")
            (repo / "example.py").write_text("pass\n", encoding="utf-8")
            scope = runpy.run_path(str(ROOT / "bin/code-check"))
            checker = scope["_hook_check"]
            good = subprocess.CompletedProcess([], 0, "", "")
            for outcome, status in ((good, 0), (subprocess.TimeoutExpired("fixture", 1), 2),
                                    (subprocess.CompletedProcess([], 1, "PRIVATE_FIXTURE", ""), 2)):
                with (
                    self.subTest(status=status, outcome=type(outcome)),
                    patch.dict(checker.__globals__, {"_hook_run": Mock(
                        side_effect=outcome if isinstance(outcome, Exception) else None,
                        return_value=outcome,
                    )}),
                    patch("builtins.print") as report,
                ):
                    self.assertEqual(checker(repo, ["example.py"]), status)
                    self.assertNotIn("PRIVATE_FIXTURE", str(report.call_args))
                    if status == 0:
                        report.assert_not_called()

    def test_executable_configuration_and_symlinks_are_not_loaded(self):
        with tempfile.TemporaryDirectory() as directory:
            repo = Path(directory).resolve()
            (repo / ".ls-lint.yml").write_text("ls: {}\n", encoding="utf-8")
            (repo / "example.ts").write_text("export const foo = 1;\n", encoding="utf-8")
            (repo / "prettier.config.js").write_text("throw Error('PRIVATE_FIXTURE')", encoding="utf-8")
            scope = runpy.run_path(str(ROOT / "bin/code-check"))
            checker = scope["_hook_check"]
            run = Mock()
            with patch.dict(checker.__globals__, {"_hook_run": run}), patch("builtins.print"):
                self.assertEqual(checker(repo, ["example.ts"]), 2)
                (repo / "alias.py").symlink_to("example.ts")
                self.assertEqual(checker(repo, ["alias.py"]), 2)
            run.assert_not_called()


class PrePushTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name).resolve()
        self.repo = self.home / "projeto local"
        self.repo.mkdir()
        self.hook = self.repo / ".githooks/pre-push"

    def init(self, *args, check=True):
        return subprocess.run([str(INIT), str(self.repo), *args], check=check, text=True, capture_output=True)

    def test_profiles_and_dry_run(self):
        for language in ("python", "typescript"):
            for profile in ("strict-mantis", "adapt-existing"):
                with self.subTest(language=language, profile=profile):
                    args = ("--template", language, "--profile", profile)
                    self.init(*args, "--dry-run")
                    self.assertFalse(self.hook.parent.exists())
                    self.init(*args)
                    self.assertTrue(os.access(self.hook, os.X_OK))
                    self.hook.unlink()
                    self.hook.parent.rmdir()

    def test_preserves_custom_hook_even_with_force(self):
        self.hook.parent.mkdir()
        self.hook.write_bytes(b"custom\n")
        before = self.hook.stat()
        for args in ((), ("--force",)):
            self.init(*args)
            self.assertEqual(self.hook.read_bytes(), b"custom\n")
            self.assertEqual(self.hook.stat().st_mode, before.st_mode)

    def test_rejects_symlinks_without_writing_outside_the_project(self):
        self.hook.parent.symlink_to(self.home, target_is_directory=True)
        self.assertNotEqual(self.init("--force", check=False).returncode, 0)
        self.assertFalse((self.home / "pre-push").exists())
        self.hook.parent.unlink()
        self.hook.parent.mkdir()
        self.hook.symlink_to(self.home / "outside")
        self.assertNotEqual(self.init(check=False).returncode, 0)
        self.assertFalse((self.home / "outside").exists())

    def test_optional_ci_is_created_only_on_request_and_never_replaced(self):
        workflow = self.repo / ".github/workflows/mantis.yml"
        self.init()
        self.assertFalse(workflow.exists())
        self.init("--github-actions", "--dry-run")
        self.assertFalse(workflow.exists())
        self.init("--github-actions", "--profile", "adapt-existing")
        self.assertIn("code-check .", workflow.read_text(encoding="utf-8"))
        workflow.write_bytes(b"custom\n")
        self.init("--github-actions", "--force")
        self.assertEqual(workflow.read_bytes(), b"custom\n")

    def test_refuses_symlinked_workflow_directory(self):
        (self.repo / ".github").symlink_to(self.home, target_is_directory=True)
        self.assertNotEqual(self.init("--github-actions", check=False).returncode, 0)
        self.assertFalse((self.home / "workflows").exists())
        self.assertFalse(self.hook.exists())

    def test_push_to_local_remote(self):
        tools = self.home / "tools"
        tools.mkdir()
        (tools / "python3").symlink_to(sys.executable)
        checker = tools / "code-check"
        checker.symlink_to(ROOT / "bin/code-check")
        self.init("--profile", "adapt-existing")
        env = {
            "HOME": str(self.home), "PATH": str(tools), "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_ALLOW_PROTOCOL": "file", "GIT_CONFIG_GLOBAL": os.devnull,
        }

        def git(*args, check=True):
            return subprocess.run(
                ["/usr/bin/git", "-c", "user.name=Fixture", "-c", "user.email=test@example.invalid", *args],
                env=env, cwd=self.home, text=True, capture_output=True, check=check,
            )

        git("init", "-q", "-b", "main", str(self.repo))
        git("-C", str(self.repo), "add", ".")
        git("-C", str(self.repo), "commit", "-qm", "template")
        git("clone", "--bare", str(self.repo), "remote.git")
        git("clone", "-c", "core.hooksPath=.githooks", "remote.git", "clone")
        clone = self.home / "clone"
        self.assertTrue(os.access(clone / ".githooks/pre-push", os.X_OK))
        self.assertIn("100755", git("-C", "clone", "ls-files", "-s", ".githooks/pre-push").stdout)
        git("-C", "clone", "commit", "--allow-empty", "-qm", "candidate")
        original = git("-C", "remote.git", "rev-parse", "main").stdout

        def blocked(message):
            result = git("-C", "clone", "push", check=False)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn(message, result.stderr)
            self.assertEqual(git("-C", "remote.git", "rev-parse", "main").stdout, original)

        blocked("ls-lint")
        (tools / "ast-grep").symlink_to("/usr/bin/true")
        lint = tools / "ls-lint"
        lint.write_text("#!/bin/sh\n[ ! -f invalid ]\n", encoding="utf-8")
        lint.chmod(0o700)
        (clone / "invalid").touch()
        blocked("ls-lint")
        (clone / "invalid").unlink()
        checker.unlink()
        blocked("code-check")
        checker.symlink_to(ROOT / "bin/code-check")
        git("-C", "clone", "push")
        self.assertEqual(git("-C", "remote.git", "rev-parse", "main").stdout,
                         git("-C", "clone", "rev-parse", "HEAD").stdout)


class RestrictedSetupTests(unittest.TestCase):
    def test_scaffold_and_adoption_preserve_text(self):
        for profile, template in (("strict-mantis", "python"), ("strict-mantis", "typescript"),
                                  ("adapt-existing", "python")):
            with self.subTest(profile=profile, template=template), tempfile.TemporaryDirectory() as tmp:
                repo = Path(tmp)
                agents = repo / "AGENTS.md"
                if profile == "adapt-existing":
                    agents.write_bytes(b"# Human instructions\r\nKeep this.\r\n")
                    (repo / ".ls-lint.yml").write_text("ls: {}\n", encoding="utf-8")
                cmd = [str(INIT), tmp, "--profile", profile, "--template", template, "--force"]
                subprocess.run([*cmd, "--dry-run"], capture_output=True, check=True)
                if profile == "adapt-existing":
                    self.assertEqual(agents.read_bytes(), b"# Human instructions\r\nKeep this.\r\n")
                else:
                    self.assertFalse(agents.exists())
                subprocess.run(cmd, capture_output=True, check=True)
                before = agents.read_bytes()
                self.assertIn(b"<!-- BEGIN MANTIS-CODEX -->", before)
                self.assertIn(b"scan_python_file", before)
                subprocess.run(cmd, capture_output=True, check=True)
                self.assertEqual(agents.read_bytes(), before)
                if profile == "adapt-existing":
                    self.assertTrue(before.startswith(b"# Human instructions\r\nKeep this.\r\n"))
                agents.write_bytes(before + b"<!-- END MANTIS-CODEX -->\n")
                result = subprocess.run(cmd, capture_output=True, check=False)
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(agents.read_bytes(), before + b"<!-- END MANTIS-CODEX -->\n")

    def test_native_rules_refuse_conflicting_files_and_symlinked_rules(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp).resolve()
            codex = home / ".codex-mantis"
            with patch.object(sys, "path", [str(RENDER.parent), *sys.path]):
                render = runpy.run_path(str(RENDER))
            with (
                patch.dict(os.environ, {"CODEX_HOME": str(codex), "CODEX_RESTRICTED_PROFILE": "1"}, clear=True),
                patch("sys.platform", "linux"),
                patch("builtins.print"),
            ):
                configure = render["_mantis_codex"]
                configure(home, home / "prefix", False, True)
                self.assertFalse(codex.exists())
                rules = codex / "rules"
                rules.mkdir(parents=True)
                native = rules / "mantis-restricted.rules"
                native.write_text("# operator rule\n", encoding="utf-8")
                with self.assertRaises(render["CodexPolicyError"]):
                    configure(home, home / "prefix", False, False)
                self.assertFalse((codex / "hooks.json").exists())
                native.unlink()
                rules.rmdir()
                rules.symlink_to(home)
                with self.assertRaises(render["CodexPolicyError"]):
                    configure(home, home / "prefix", False, False)
                self.assertFalse((home / "mantis-restricted.rules").exists())

    def test_native_rules_are_dedicated_and_stop_is_restricted(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp).resolve()
            with patch.object(sys, "path", [str(RENDER.parent), *sys.path]):
                render = runpy.run_path(str(RENDER))
            configure = render["_mantis_codex"]
            for dedicated, restricted in ((False, False), (False, True), (True, True)):
                codex = home / (".codex-mantis" if dedicated else ".codex")
                with (
                    patch.dict(os.environ, {"CODEX_HOME": str(codex), "CODEX_RESTRICTED_PROFILE": str(int(restricted))},
                               clear=True),
                    patch("sys.platform", "linux"),
                ):
                    configure(home, home / "prefix", False, False)
                hooks = json.loads((codex / "hooks.json").read_text(encoding="utf-8"))["hooks"]
                self.assertEqual("Stop" in hooks, restricted)
                self.assertEqual((codex / "rules/mantis-restricted.rules").is_file(), dedicated)


if __name__ == "__main__":
    unittest.main()
