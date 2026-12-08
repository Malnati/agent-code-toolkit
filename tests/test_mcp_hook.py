"""Testes dos contratos do hook sem executar ferramentas do agente."""
import hashlib
import json
import os
import runpy
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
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


class RestrictedHookTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name).resolve()
        self.prefix = self.home / "prefix"
        self.work = self.home / "work"
        self.work.mkdir()
        (self.work / "notes.md").write_text("text", encoding="utf-8")
        (self.work / "example.py").write_text("pass", encoding="utf-8")
        (self.work / "alias.md").symlink_to("example.py")
        (self.work / "alias.py").symlink_to("notes.md")
        self.cli = self.prefix / "bin/orca-ide"
        self.cli.parent.mkdir(parents=True)
        self.cli.touch(mode=0o700)
        self.gnome = self.home / "orca"
        self.gnome.touch(mode=0o700)
        self.config = self.home / "config.toml"
        with patch.object(sys, "path", [str(GUARD.parent), *sys.path]):
            self.guard = runpy.run_path(str(GUARD))

    def invoke(self, command, reason=None, *, phase="pre", **env):
        payload = {"tool_name": "Bash", "tool_input": {"command": command}, "cwd": str(self.work)}
        stdout, stderr = StringIO(), StringIO()
        with (
            patch.dict(os.environ, {"CODEX_HOME": str(self.home), **env}, clear=True),
            patch("shutil.which", side_effect=lambda name, **kwargs: {
                "grep": "/usr/bin/grep", "rg": "/usr/bin/rg",
                "orca-ide": str(self.cli), str(self.cli): str(self.cli),
                "orca": str(self.gnome), str(self.gnome): str(self.gnome),
            }.get(name)),
            patch("pathlib.Path.resolve", autospec=True, side_effect=Path.resolve) as resolution,
            patch("sys.stdin", StringIO(json.dumps(payload))),
            patch("subprocess.Popen") as spawn,
            redirect_stdout(stdout),
            redirect_stderr(stderr),
        ):
            actual_resolve = resolution.side_effect
            resolution.side_effect = lambda path, *a, **kw: (
                path if path == Path("/usr/bin/rg") else actual_resolve(path, *a, **kw)
            )
            rc = self.guard["main"]([
                "--phase", phase, "--format", "codex",
                "--restricted-shell", str(self.prefix / "bin/toolkit-doctor"),
            ])
            spawn.assert_not_called()
        self.assertEqual(rc, 0)
        self.assertEqual(stderr.getvalue(), "")
        raw = stdout.getvalue()
        self.assertNotIn("PRIVATE_FIXTURE", raw)
        self.assertNotIn(str(self.home), raw)
        body = json.loads(raw)
        if reason is None:
            self.assertEqual(body, {})
            return ""
        explanation = body["hookSpecificOutput"]["permissionDecisionReason"]
        self.assertEqual(body, {"hookSpecificOutput": {
            "hookEventName": "PreToolUse", "permissionDecision": "deny",
            "permissionDecisionReason": explanation,
        }})
        self.assertIn(reason, explanation)
        self.assertIn("Próximo passo:", explanation)
        return explanation

    def test_literal_search_and_denied_forms(self):
        self.invoke("grep -F -- PRIVATE_FIXTURE notes.md")
        self.invoke("rg --no-config -F -- PRIVATE_FIXTURE notes.md", RIPGREP_CONFIG_PATH="fixture")
        for command in (
            "grep -F -- PRIVATE_FIXTURE notes.md > file.log",
            "grep -F -- PRIVATE_FIXTURE notes.md && git rev-parse HEAD",
            "grep -F -- PRIVATE_FIXTURE notes.md example.py",
            "grep -rF -- PRIVATE_FIXTURE notes.md",
            "grep -F -- PRIVATE_FIXTURE",
            "grep -F -- PRIVATE_FIXTURE example.py",
            "grep -F -- PRIVATE_FIXTURE alias.md",
            "grep -F -- PRIVATE_FIXTURE alias.py",
            "grep -F -- PRIVATE_FIXTURE missing.md",
        ):
            with self.subTest(command=command):
                self.invoke(command, "arquivos textuais")
        self.invoke("rg -F -- PRIVATE_FIXTURE notes.md", "arquivos textuais", RIPGREP_CONFIG_PATH="fixture")

    def test_structural_and_symbol_routes_do_not_copy_request(self):
        for command, tool in (
            ("ast-grep -p PRIVATE_FIXTURE > file.log", "ast-grep"),
            ("cd src && ctags PRIVATE_FIXTURE", "Serena"),
            ("rg -n PRIVATE_FIXTURE example.py", "arquivos textuais"),
            ("find . -name PRIVATE_FIXTURE", "Serena"),
            ("tool-PRIVATE_FIXTURE --x", "comando não reconhecido"),
        ):
            with self.subTest(command=command):
                self.assertNotIn("Exemplo", self.invoke(command, tool))

    def test_unverified_registry_has_no_example(self):
        command = "sg -p PRIVATE_FIXTURE"
        self.assertNotIn("Exemplo", self.invoke(command, "confira nesta sessão"))
        for config in (
            '[mcp_servers.ast-grep]\ncommand = "PRIVATE_FIXTURE"\n',
            '[mcp_servers.ast-grep]\nenabled = false\n',
            '[mcp_servers.ast-grep]\nurl = "https://example.invalid"\n',
            '[mcp_servers.ast-grep\n',
        ):
            self.config.write_text(config, encoding="utf-8")
            self.assertNotIn("Exemplo", self.invoke(command, "confira nesta sessão"))

    def test_example_requires_matching_local_distribution(self):
        command = "sg -p PRIVATE_FIXTURE"
        install = self.prefix / "share/agent-code-toolkit"
        release = "fixture-release"
        runtime = install / "state/mcp-dependencies/ast-grep" / release
        helper = install / "install/mcp_install.py"
        source = runtime / "source/main.py"
        for path in (helper, source, runtime / "bin/ast-grep", runtime / "venv/bin/python"):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.touch(mode=0o700)
        (runtime / "ready").write_text(release, encoding="utf-8")
        approved = {"command": sys.executable, "args": [
            "-B", str(helper), "_launch-tool", "ast-grep", str(self.prefix), "agent",
        ]}
        evidence = self.home / "evidence.json"
        empty_digest = hashlib.sha256(b"").hexdigest()
        evidence.write_text(json.dumps({
            "source": empty_digest,
            "install_files": {"install/mcp_install.py": empty_digest},
            "runtimes": {"Linux-x86_64": release},
        }), encoding="utf-8")
        namespace = self.guard["main"].__globals__
        with (
            patch.dict(namespace, {"AST_GREP_EVIDENCE": evidence}),
            patch("platform.system", return_value="Linux"),
            patch("platform.machine", return_value="x86_64"),
        ):
            for extra in ({}, {"enabled": False}, {"disabled_tools": ["find_code"]},
                          {"enabled_tools": ["dump_syntax_tree"]}, {"command": "other-python"}):
                entry = {**approved, **extra}
                self.config.write_text("[mcp_servers.ast-grep]\n" + "\n".join(
                    f"{key} = {json.dumps(value)}" for key, value in entry.items()
                ), encoding="utf-8")
                reason = self.invoke(command, "confira nesta sessão")
                if extra:
                    self.assertNotIn("Exemplo", reason)
                else:
                    sample = reason.partition("Exemplo fictício de find_code: ")[2].removesuffix(".")
                    self.assertEqual(json.loads(sample), {
                        "project_folder": "/projeto-ficticio",
                        "pattern": "def exemplo(): pass", "language": "python",
                    })
            self.config.write_text("[mcp_servers.ast-grep]\n" + "\n".join(
                f"{key} = {json.dumps(value)}" for key, value in approved.items()
            ), encoding="utf-8")
            source.write_text("# diferente da distribuição pinada\n", encoding="utf-8")
            self.assertNotIn("Exemplo", self.invoke(command, "confira nesta sessão"))
            source.write_bytes(b"")
            helper.write_text("# outro lançador\n", encoding="utf-8")
            self.assertNotIn("Exemplo", self.invoke(command, "confira nesta sessão"))

    def test_security_requires_equivalent_operation_and_artifact(self):
        self.invoke("bandit PRIVATE_FIXTURE.py", "scan_python_file")
        self.invoke("bandit -r PRIVATE_FIXTURE", "scan_python_project")
        for command in ("bandit PRIVATE_FIXTURE.ts", "trivy image PRIVATE_FIXTURE",
                        "ruff check PRIVATE_FIXTURE.py", "bandit -f json PRIVATE_FIXTURE.py"):
            with self.subTest(command=command):
                explanation = self.invoke(command, "confira nesta sessão")
                self.assertNotIn("scan_python_", explanation)
                self.assertNotIn("Exemplo", explanation)

    def test_orca_queries_and_denials(self):
        for query in ("status", "worktree ps", "agent list", "repo list",
                      "orchestration run-current", "skills get orca-cli"):
            for flag in ("", " --json"):
                self.invoke(f"orca-ide {query}{flag}")
        self.invoke("orca-ide status", ORCA_CLI_COMMAND=str(self.cli))
        self.invoke(f"{self.cli} status", ORCA_CLI_COMMAND=str(self.cli))
        self.invoke("$ORCA_CLI_COMMAND status", "Próximo passo:", ORCA_CLI_COMMAND=str(self.cli))
        for command in ("orca-ide worktree remove PRIVATE_FIXTURE", "orca-ide --env test status",
                        "orca-ide status --json --json", "orca-ide --json status", "orca status",
                        "orca-ide orchestration status", "orca-ide orchestration run-current --full",
                        "orca-ide skills get --help", "orca-ide skills get orca-cli --full",
                        "orca-ide skills get ../orca-cli", "orca-ide repo list extra"):
            with self.subTest(command=command):
                self.invoke(command, "Orca")
        self.invoke("orca-ide status", "Orca", ORCA_CLI_COMMAND="missing")
        self.invoke("orca status", "Orca", ORCA_CLI_COMMAND="orca")
        self.cli.unlink()
        self.cli.symlink_to(self.gnome)
        self.invoke("orca-ide status", "Orca")

    def test_post_hook_does_not_route_restricted_shell(self):
        self.invoke("sg -p PRIVATE_FIXTURE", phase="post")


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
    runner = unittest.TextTestRunner(stream=StringIO(), verbosity=0)
    result = runner.run(unittest.defaultTestLoader.loadTestsFromModule(sys.modules[__name__]))
    failures = ", ".join(test.id() for test, _ in result.failures + result.errors)
    if result.wasSuccessful():
        print(f"[LOG] {result.testsRun} testes passaram. Próximo passo: rode a suíte do toolkit.")
    else:
        print(f"[ERRO] Falhas: {failures}. Próximo passo: revise os contratos indicados.", file=sys.stderr)
    raise SystemExit(not result.wasSuccessful())
