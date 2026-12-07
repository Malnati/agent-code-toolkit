"""Offline CLI contracts. No agent, scanner, registry, or Podman is started."""
from __future__ import annotations

import json
import hashlib
from argparse import Namespace
import os
import shutil
import subprocess
import tempfile
import tomllib
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
INSTALL = ROOT / "install/install.sh"
AGENTS = "claude,cursor,codex,antigravity,opencode,copilot"
REPO_FILES = (".mcp.json", ".cursor/mcp.json", ".codex/config.toml",
              ".agents/mcp_config.json", "opencode.jsonc")
USER_FILES = (".claude.json", ".cursor/mcp.json", ".codex/config.toml",
              ".gemini/config/mcp_config.json", ".config/opencode/opencode.jsonc",
              ".copilot/mcp-config.json")


class TestMCPInstall(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.home = self.root / "home"
        self.repo = self.root / "project"
        self.home.mkdir()
        self.repo.mkdir()
        subprocess.run(["git", "init", "-q", str(self.repo)], check=True)
        self.env = {"HOME": str(self.home), "PATH": os.environ["PATH"]}
        self.prefix = self.home / "prefix"

    def cli(self, action, *options):
        env = dict(self.env)
        return subprocess.run(
            ["sh", str(INSTALL), "mcp", action, "--prefix", str(self.prefix),
             "--repo", str(self.repo), *options],
            env=env, cwd=self.repo, text=True, capture_output=True, check=False,
        )

    def register(self, action="install", *options):
        return self.cli(action, "--agents", AGENTS, "--servers", "ast-grep,serena", *options)

    def assert_success(self, result):
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("Próximo passo:", result.stdout + result.stderr)
        self.assertNotIn("Traceback", result.stdout + result.stderr)

    def assert_refused(self, result, word):
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn(word, result.stdout + result.stderr)
        self.assertIn("Próximo passo:", result.stdout + result.stderr)
        self.assertNotIn("Traceback", result.stdout + result.stderr)

    def test_list_has_all_tool_contracts(self):
        result = self.cli("list", "--json")
        self.assert_success(result)
        result = json.loads(result.stdout)
        self.assertEqual(len(result["resources"]), 18)
        self.assertEqual(len({row["resource"] for row in result["resources"]}), 18)
        for row in result["resources"]:
            self.assertIsInstance(row["inputs"], list)
            self.assertTrue(row["outputs"] and row["product"])
        self.assertEqual(set(result["third_party"]), {"ast-grep", "serena"})
        self.assert_refused(self.cli("list", "--servers", "unknown"), "unknown")
        self.assert_refused(self.cli("wrong"), "ERRO")

    def test_documented_inventory_matches_the_catalog(self):
        result = self.cli("list")
        self.assert_success(result)
        report = result.stdout.split("\n\n", 1)[1].rsplit("\n\nTerceiros:", 1)[0]
        doc = ROOT.joinpath("docs/inventory.md").read_text()
        documented = doc.split("<!-- BEGIN mcp-inventory -->", 1)[1].split("<!-- END mcp-inventory -->", 1)[0]
        self.assertEqual(documented.strip(), report.strip())

    def test_packaged_inventory_and_typescript_gate_verify_without_network(self):
        copy = '''
set -eu
REPO_ROOT=$1
PREFIX=$2
TOOLKIT_LIB=$PREFIX/lib/agent-code-toolkit
TOOLKIT_SHARE=$PREFIX/share/agent-code-toolkit
TOOLKIT_STATE=$TOOLKIT_SHARE/state
DRY_RUN=0
. "$REPO_ROOT/install/lib/common.sh"
. "$REPO_ROOT/install/lib/packages.sh"
install_packages
install_bins
install_share
'''
        subprocess.run(["sh", "-c", copy, "copy-test", str(ROOT), str(self.prefix)],
                       env=self.env, capture_output=True, check=True)
        verify = self.prefix / "share/agent-code-toolkit/install/verify.py"
        command = ["python3", "-B", str(verify), "--prefix", str(self.prefix), "--installed-only"]
        result = subprocess.run(command, env=self.env, capture_output=True, text=True, check=False)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        catalog = self.prefix / "share/agent-code-toolkit/manifest/mcp.json"
        digest_input = catalog.read_text()
        catalog.write_text("{}")
        divergent = subprocess.run(command, env=self.env, capture_output=True, text=True, check=False)
        self.assertEqual(divergent.returncode, 1)
        catalog.write_text(digest_input)
        (self.prefix / "lib/agent-code-toolkit/ts-deploy-sec-mcp/run-isolated").unlink()
        missing = subprocess.run(command, env=self.env, capture_output=True, text=True, check=False)
        self.assertEqual(missing.returncode, 1)

    def test_repo_refuses_config_link_without_touching_target(self):
        manual = self.home / "manual.json"
        manual.write_text('{"mcpServers":{}}')
        link = self.repo / ".mcp.json"
        link.symlink_to(manual)
        self.assert_refused(self.register("install", "--yes"), "simbólico")
        self.assertEqual(manual.read_text(), '{"mcpServers":{}}')
        self.assertFalse(self.prefix.exists())

    def test_repo_refuses_a_destination_that_git_is_forced_to_include(self):
        (self.repo / ".gitignore").write_text("!/.mcp.json\n")
        result = self.register("install", "--yes")
        self.assert_refused(result, "excluído do Git")
        self.assertFalse((self.repo / ".mcp.json").exists())
        self.assertFalse(self.prefix.exists())

    def test_read_only_destination_is_not_replaced(self):
        config = self.repo / ".mcp.json"
        config.write_text('{"mcpServers":{}}')
        config.chmod(0o400)
        self.assert_refused(self.register("install", "--yes"), "protegido")
        self.assertEqual(config.read_text(), '{"mcpServers":{}}')
        self.assertFalse(self.prefix.exists())

    def test_repo_lifecycle(self):
        self.assert_success(self.register("install", "--yes"))
        files = [self.repo / rel for rel in REPO_FILES]
        self.assertTrue(all(path.is_file() for path in files))
        self.assertIn("ast-grep", tomllib.loads(files[2].read_text())["mcp_servers"])
        for rel in REPO_FILES:
            self.assertEqual(subprocess.run(["git", "-C", str(self.repo), "check-ignore", rel],
                                            capture_output=True).returncode, 0)
        snapshot = {path: (path.read_bytes(), path.stat().st_mtime_ns) for path in files}
        self.assert_success(self.register("install", "--yes"))
        self.assertEqual(snapshot, {path: (path.read_bytes(), path.stat().st_mtime_ns) for path in files})
        self.assert_success(self.register("doctor"))
        self.assert_success(self.register("uninstall", "--yes"))
        self.assertFalse(any(path.exists() for path in files))
        self.assertFalse(any((self.home / rel).exists() for rel in USER_FILES))
        self.assert_success(self.register("uninstall", "--yes"))

    def test_dependency_plan_binds_scope_and_does_not_write(self):
        first = self.register("install", "--dry-run", "--json")
        self.assert_success(first)
        plan = json.loads(first.stdout)
        self.assertRegex(plan["sha256"], r"^[0-9a-f]{64}$")
        self.assertEqual(plan, json.loads(self.register("install", "--dry-run", "--json").stdout))
        self.assertNotEqual(plan["sha256"], json.loads(self.register(
            "install", "--dry-run", "--json", "--scope", "user").stdout)["sha256"])
        self.assertNotEqual(plan["sha256"], json.loads(self.cli(
            "install", "--dry-run", "--json", "--agents", "cursor", "--servers", "ast-grep").stdout)["sha256"])
        self.assertFalse(self.prefix.exists())
        self.assertFalse((self.repo / ".mcp.json").exists())
        self.assert_refused(self.register("install", "--dry-run", "--approve-deps", plan["sha256"]), "incompatíveis")
        self.assert_refused(self.register("uninstall", "--yes", "--approve-deps", plan["sha256"]), "incompatíveis")

    def test_dependency_approval_rejects_invalid_or_stale_digest_without_writes(self):
        digest = json.loads(self.register("install", "--dry-run", "--json").stdout)["sha256"]
        for supplied in ("not-a-digest", "a" * 64):
            self.assert_refused(self.register("install", "--yes", "--approve-deps", supplied), "SHA-256")
        self.assert_refused(self.register("install", "--scope", "user", "--yes",
                                          "--approve-deps", digest), "SHA-256")
        self.assert_refused(self.register("install", "--approve-deps", digest), "--yes")
        self.assertFalse(self.prefix.exists())
        self.assertFalse((self.repo / ".mcp.json").exists())

    def test_approval_calls_provision_before_registration_and_never_on_conflict(self):
        from install import mcp_install
        opts = ["--agents", "cursor", "--servers", "ast-grep", "--prefix", str(self.prefix),
                "--repo", str(self.repo)]
        goal = self.repo / ".cursor/mcp.json"
        digest = json.loads(self.cli("install", *opts[:4], "--dry-run", "--json").stdout)["sha256"]
        with patch.object(mcp_install, "provision_dependencies") as provision:
            link = self.repo / ".cursor"
            link.mkdir()
            goal.write_text("{not valid JSON}")
            with self.assertRaises(mcp_install.Refusal):
                mcp_install.cli(["install", *opts, "--yes", "--approve-deps", digest])
            provision.assert_not_called()
            goal.unlink()
            provision.side_effect = mcp_install.Refusal("Falha controlada. Próximo passo: reponha a dependência.")
            with self.assertRaises(mcp_install.Refusal):
                mcp_install.cli(["install", *opts, "--yes", "--approve-deps", digest])
            self.assertFalse(goal.exists())
            provision.side_effect = lambda *_args: self.assertFalse(goal.exists())
            self.assertEqual(mcp_install.cli(["install", *opts, "--yes", "--approve-deps", digest]), 0)
            self.assertTrue(goal.exists())
            self.assertEqual(provision.call_count, 2)

    def test_interactive_approval_requires_the_exact_hash(self):
        from install import mcp_install
        plan = {"sha256": "a" * 64, "dependencies": [{"server": "fixture"}]}
        ns = Namespace(dry_run=False, yes=False, approve_deps=None, deps_dir=None)
        with patch.object(mcp_install, "provision_dependencies") as apply, patch("sys.stderr"):
            for answer in ("", "incorrect"):
                with patch("builtins.input", return_value=answer), self.assertRaises(mcp_install.Refusal):
                    mcp_install.review_dependencies(ns, plan, self.prefix)
            apply.assert_not_called()
            with patch("builtins.input", return_value=plan["sha256"]):
                mcp_install.review_dependencies(ns, plan, self.prefix)
            apply.assert_called_once_with(self.prefix, plan["dependencies"], None)

    def test_local_acquisition_checks_hash_without_network(self):
        from install import mcp_dependencies as deps
        local = self.root / "local"
        local.mkdir()
        payload = local / "source.tar.gz"
        target = self.root / "download"
        item = {"name": payload.name, "sha256": hashlib.sha256(b"expected").hexdigest()}
        with patch.object(deps, "run_step") as command:
            with self.assertRaises(deps.DependencyError):
                deps.fetch(item, target, local, {})
            payload.write_bytes(b"bad")
            with self.assertRaisesRegex(deps.DependencyError, "SHA-256"):
                deps.fetch(item, target, local, {})
            payload.write_bytes(b"expected")
            deps.fetch(item, target, local, {})
            self.assertEqual(target.read_bytes(), b"expected")
            command.assert_not_called()

    def test_gate_pulls_only_a_missing_approved_digest_on_rootless_runtime(self):
        from install import mcp_dependencies as deps
        image = "registry.example/scanners@sha256:" + "a" * 64
        ok, absent, broken = Mock(returncode=0, stdout="true"), Mock(returncode=1), Mock(returncode=125)
        with patch.object(deps.shutil, "which", return_value="/bin/podman"), patch.object(deps, "run_step") as run:
            for responses, allow in (([Mock(returncode=0, stdout="false")], True),
                                     ([ok, broken], True), ([ok, absent], False)):
                run.reset_mock()
                run.side_effect = responses
                with self.assertRaises(deps.DependencyError):
                    deps.image_ready(image, allow_pull=allow)
                self.assertFalse(any("pull" in c.args[0] for c in run.call_args_list))
            run.reset_mock()
            run.side_effect = [ok, absent, ok, ok]
            deps.image_ready(image, allow_pull=True)
            self.assertEqual(run.call_args_list[2].args[0], ["/bin/podman", "pull", "--tls-verify=true", image])
            run.reset_mock()
            run.side_effect = [ok, ok]
            deps.image_ready(image, allow_pull=True)
            self.assertEqual(run.call_count, 2)

    def test_user_lifecycle_and_preservation(self):
        claude = self.home / ".claude.json"
        claude.write_text('{"mcpServers":{"manual":{"command":"preserve"}},"projects":{}}')
        self.assert_success(self.register("install", "--scope", "user", "--yes"))
        self.assertTrue(all((self.home / rel).is_file() for rel in USER_FILES))
        self.assertFalse(any((self.repo / rel).exists() for rel in REPO_FILES))
        self.assert_success(self.register("doctor", "--scope", "user"))
        self.assert_success(self.register("uninstall", "--scope", "user", "--yes"))
        self.assertEqual(json.loads(claude.read_text()), {"mcpServers":{"manual":{"command":"preserve"}},"projects":{}})

    def test_install_refuses_missing_confirmation_and_invalid_config_before_write(self):
        self.assert_refused(self.register(), "--yes")
        self.assert_success(self.register("install", "--dry-run"))
        self.assertFalse((self.repo / ".mcp.json").exists())
        self.assertFalse(self.prefix.exists())
        cursor = self.repo / ".cursor/mcp.json"
        cursor.parent.mkdir()
        cursor.write_text("{ invalid }")
        self.assert_refused(self.register("install", "--yes"), "mcp.json")
        self.assertFalse((self.repo / ".mcp.json").exists())

    def test_install_refuses_tracked_file_and_conflicting_definition(self):
        config = self.repo / ".mcp.json"
        original = '{"mcpServers":{"ast-grep":{"command":"custom"}}}'
        config.write_text(original)
        self.assert_refused(self.register("install", "--yes"), "ast-grep")
        self.assertEqual(config.read_text(), original)
        subprocess.run(["git", "-C", str(self.repo), "add", ".mcp.json"], check=True)
        self.assert_refused(self.register("install", "--yes"), "versionado")
        self.assertEqual(config.read_text(), original)

    def test_doctor_and_uninstall_fail_closed_on_drift(self):
        self.assert_refused(self.register("doctor"), "ausente")
        self.assert_success(self.register("install", "--yes"))
        config = self.repo / ".mcp.json"
        data = json.loads(config.read_text())
        data["mcpServers"]["serena"]["command"] = "operator-change"
        config.write_text(json.dumps(data))
        self.assert_refused(self.register("doctor"), "serena")
        self.assert_refused(self.register("uninstall", "--yes"), "serena")
        self.assertEqual(json.loads(config.read_text()), data)
        self.assertTrue((self.repo / ".cursor/mcp.json").exists())

    def test_codex_preserves_per_tool_approvals(self):
        opts = ("--scope", "user", "--agents", "codex", "--servers", "serena")
        self.assert_success(self.cli("install", *opts, "--yes"))
        config = self.home / ".codex/config.toml"
        marker = "# agent-code-toolkit MCP serena end"
        approval = '[mcp_servers."serena".tools.serena_repl]\napproval_mode = "approve"\n'
        config.write_text(config.read_text().replace(marker, approval + marker))
        before = config.read_bytes()
        self.assert_success(self.cli("doctor", *opts))
        self.assert_refused(self.cli("doctor", *opts, "--require-ready"), "Dependências MCP ausentes")
        self.assert_success(self.cli("install", *opts, "--yes"))
        self.assertEqual(config.read_bytes(), before)

    def test_jsonc_comments_and_open_code_v1(self):
        config = self.repo / "opencode.jsonc"
        config.write_text('{\n  // Keep this comment\n  "mcp": {"unmanaged": {"type":"local","command":["manual"],},},\n}\n')
        opts = ("--agents", "opencode", "--servers", "serena", "--opencode-version", "1")
        self.assert_success(self.cli("install", *opts, "--yes"))
        self.assertIn("// Keep this comment", config.read_text())
        self.assertIn('"enabled": true', config.read_text())
        self.assert_success(self.cli("doctor", *opts))
        self.assert_success(self.cli("uninstall", *opts, "--yes"))
        self.assertIn("unmanaged", config.read_text())
        self.assertNotIn('"serena"', config.read_text())

    def test_gate_needs_trusted_setup_and_real_digest(self):
        opts = ("--agents", "cursor", "--servers", "py-deploy-sec-mcp")
        self.assert_refused(self.cli("install", *opts, "--yes"), "--gate-config")
        profile = self.home / "py-gate.json"
        profile.write_text('{"image":"registry.test/example:latest"}')
        profile.chmod(0o600)
        self.assert_refused(self.cli("install", *opts, "--gate-config", str(profile), "--yes"), "image")
        self.assertFalse((self.repo / ".cursor/mcp.json").exists())

    def test_gates_register_without_starting_and_launch_only_with_rootless_image(self):
        shared = self.prefix / "share/agent-code-toolkit/install"
        shared.mkdir(parents=True)
        shutil.copyfile(INSTALL.parent / "mcp_install.py", shared / "mcp_install.py")
        shutil.copyfile(INSTALL.parent / "mcp_dependencies.py", shared / "mcp_dependencies.py")
        profile = self.home / "profile.json"
        data = {"image": "registry.test/scan@sha256:" + "a" * 64}
        for key in ("release", "policy", "databases", "artifacts"):
            location = self.home / key
            location.mkdir(mode=0o700)
            data[key] = str(location)
        profile.write_text(json.dumps(data))
        profile.chmod(0o600)
        toolbin = self.root / "bin"
        toolbin.mkdir()
        marker = self.root / "probe"
        podman = toolbin / "podman"
        rootless, image_missing = toolbin / "not-rootless", toolbin / "image-missing"
        podman.write_text(f'#!/bin/sh\nprintf "%s\\n" "$1" >> "{marker}"\n'
                          'case "$1" in\n'
                          f'  info) if [ -f "{rootless}" ]; then echo false; else echo true; fi;;\n'
                          f'  image) [ ! -f "{image_missing}" ];;\n'
                          '  *) exit 66;;\nesac\n')
        podman.chmod(0o700)
        self.env["PATH"] = f'{toolbin}:{self.env["PATH"]}'
        for server, package, script in (
            ("deploy-security-gate", "deploy-sec-mcp", "run-isolated"),
            ("py-deploy-sec-mcp", "py-deploy-sec-mcp", "launch.py"),
            ("ts-deploy-sec-mcp", "ts-deploy-sec-mcp", "run-isolated"),
        ):
            with self.subTest(server=server):
                mock = self.prefix / "lib/agent-code-toolkit" / package / script
                mock.parent.mkdir(parents=True)
                mock.write_text('print("fixture")\n' if script.endswith(".py") else '#!/bin/sh\nprintf "fixture\\n"\n')
                mock.chmod(0o700)
                opts = ("--agents", "cursor", "--servers", server, "--gate-config", str(profile))
                marker.unlink(missing_ok=True)
                self.assert_success(self.cli("install", *opts, "--yes"))
                self.assertFalse(marker.exists())
                self.assert_success(self.cli("doctor", "--agents", "cursor", "--servers", server))
                self.assertFalse(marker.exists())
                entry = json.loads((self.repo / ".cursor/mcp.json").read_text())["mcpServers"][server]
                self.assertNotIn(data["image"], json.dumps(entry))
                cmd = [entry["command"], *entry["args"]]
                result = subprocess.run(cmd, env=self.env, capture_output=True, text=True, check=False)
                self.assertEqual((result.returncode, result.stdout, result.stderr), (0, "fixture\n", ""))
                self.assertEqual(marker.read_text(), "info\nimage\n")
                for flag, expected in ((rootless, "rootless"), (image_missing, "pré-carregue")):
                    flag.touch()
                    result = subprocess.run(cmd, env=self.env, capture_output=True,
                                            text=True, check=False)
                    flag.unlink()
                    self.assert_refused(result, expected)
                    self.assertEqual(result.stdout, "")
                self.assert_success(self.cli("uninstall", "--agents", "cursor", "--servers", server, "--yes"))

    def test_legacy_installer_requires_yes_and_prints_one_report(self):
        def legacy(*options):
            return subprocess.run(["sh", str(INSTALL), "install", "--agents", "codex",
                                   "--prefix", str(self.prefix), *options],
                                  env=self.env, cwd=self.repo, text=True,
                                  capture_output=True, input="", check=False)
        refused = legacy()
        self.assert_refused(refused, "--yes")
        self.assertFalse(self.prefix.exists())
        self.assertNotIn("[s/N]", refused.stdout + refused.stderr)
        self.assert_success(legacy("--dry-run"))
        self.assertEqual(len(legacy("--dry-run").stdout.splitlines()), 1)
        bad = legacy("--dry-run", "--unexpected")
        self.assert_refused(bad, "--help")
        self.assertEqual(len(bad.stderr.splitlines()), 1)

    def test_mantis_init_reports_only_the_final_summary(self):
        script = ROOT / "bin/mantis-init"
        def invoke(*argv):
            return subprocess.run([str(script), *argv], env=self.env, cwd=self.repo,
                                  text=True, capture_output=True, check=False)
        dry = invoke(".", "--template", "python", "--dry-run")
        self.assert_success(dry)
        self.assertEqual(len(dry.stdout.splitlines()), 1)
        self.assertFalse((self.repo / "pyproject.toml").exists())
        self.assert_refused(invoke(str(self.repo / "missing")), "diretório")
        self.assert_refused(invoke(".", "--template", "wrong"), "--help")

    def test_code_check_summarizes_each_outcome_without_child_output(self):
        bin_path = self.root / "mock-bin"
        bin_path.mkdir()
        self.env["PATH"] = str(bin_path) + ":" + self.env["PATH"]
        (self.repo / ".ls-lint.yml").touch()
        fake = bin_path / "ls-lint"
        script = ROOT / "bin/code-check"
        def check(*argv):
            return subprocess.run([str(script), *argv], env=self.env, cwd=self.repo,
                                  text=True, capture_output=True, check=False)
        for code in (0, 1):
            fake.write_text(f'#!/bin/sh\nprintf "fixture scanner trace\\n" >&2\nexit {code}\n')
            fake.chmod(0o700)
            result = check(".", "--verbose")
            self.assertEqual(result.returncode, code)
            self.assertIn("Próximo passo:", result.stdout + result.stderr)
            self.assertNotIn("fixture scanner trace", result.stdout + result.stderr)
            self.assertEqual(len((result.stdout + result.stderr).splitlines()), 1)
        self.assert_refused(check(str(self.repo / "missing")), "inválido")


if __name__ == "__main__":
    unittest.main()
