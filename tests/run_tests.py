#!/usr/bin/env python3
"""Testes deterministicos do toolkit (sem rede por padrao)."""

from __future__ import annotations

import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import tomllib
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
RENDER = REPO / "install" / "render_config.py"
GUARD = REPO / "packages" / "mantis-guard" / "hook" / "mantis_repo_guard.py"
INIT = REPO / "packages" / "mantis-guard" / "scripts" / "mantis_init_repo.py"
ENGINES = ("claude", "codex", "opencode", "cursor", "copilot", "gemini")


def run_render(
    home: Path, engine: str, mode: str, *extra: str,
    codex_home: Path | None = None, restricted: bool = False,
) -> subprocess.CompletedProcess[str]:
    env = {key: value for key, value in os.environ.items() if key not in {
        "CODEX_HOME", "CODEX_ORCA_MCP_APPROVAL", "CODEX_ORCA_PROFILE", "TOOLKIT_INSTALL_REPORT",
    }}
    if codex_home is not None:
        env["CODEX_HOME"] = str(codex_home)
    if restricted:
        env["CODEX_ORCA_PROFILE"] = "1"
    return subprocess.run(
        [
            sys.executable,
            "-B",
            str(RENDER),
            "--engine",
            engine,
            "--mode",
            mode,
            "--prefix",
            str(home / "prefix"),
            "--home",
            str(home),
            *extra,
        ],
        capture_output=True,
        text=True,
        env=env,
        check=False,
    )


def snapshot(root: Path) -> dict[str, bytes]:
    result: dict[str, bytes] = {}
    for path in sorted(root.rglob("*")):
        if path.is_file() and ".bak." not in path.name:
            result[path.relative_to(root).as_posix()] = path.read_bytes()
    return result


def config_files(home: Path) -> list[Path]:
    return [
        home / ".claude" / "settings.json",
        home / ".claude" / "CLAUDE.md",
        home / ".codex" / "hooks.json",
        home / ".codex" / "AGENTS.md",
        home / ".config" / "opencode" / "opencode.json",
        home / ".config" / "opencode" / "AGENTS.md",
        home / ".cursor" / "hooks.json",
        home / ".cursor" / "rules" / "agent-code-toolkit.mdc",
        home / ".copilot" / "hooks" / "mantis-guard.json",
        home / ".copilot" / "copilot-instructions.md",
        home / ".gemini" / "config" / "plugins" / "mantis-guard" / "hooks.json",
        home / ".gemini" / "config" / "plugins" / "mantis-guard" / "plugin.json",
        home / ".gemini" / "GEMINI.md",
    ]


class ToolkitTests(unittest.TestCase):
    def test_restricted_rules_name_the_registered_diagnostic_and_orca_queries(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp).resolve()
            codex = home / ".codex"
            codex.mkdir()
            rules = codex / "AGENTS.md"
            prefix = home / "toolkit with spaces"
            for previous in (
                "Operator instructions.\n",
                "Operator instructions.\n\n<!-- BEGIN agent-code-toolkit -->\n"
                "Old instructions: run toolkit-doctor.\n<!-- END agent-code-toolkit -->\n",
            ):
                with self.subTest(previous=previous):
                    rules.write_text(previous)
                    result = run_render(home, "codex", "mantis", "--prefix", str(prefix), restricted=True)
                    self.assertEqual(result.returncode, 0, result.stderr)
                    hook = json.loads((codex / "hooks.json").read_text())
                    registered = hook["hooks"]["PreToolUse"][0]["hooks"][0]["command"]
                    doctor = shlex.split(registered)[-1]
                    self.assertEqual(doctor, str(prefix / "bin/toolkit-doctor"))
                    instructions = rules.read_text()
                    self.assertIn(f"\n{shlex.quote(doctor)}\n", instructions)
                    self.assertIn("sem argumentos", instructions)
                    for query in (
                        "status", "worktree ps", "agent list", "repo list",
                        "orchestration run-current", "skills get <id>",
                    ):
                        self.assertIn(f"\x60{query}\x60", instructions)
                    self.assertIn("terminal administrativo independente, conectado via SSH", instructions)
                    self.assertIn("caminho literal da CLI", instructions)
                    self.assertIn("Operator instructions.", instructions)
                    self.assertNotIn("Old instructions:", instructions)
                    before = snapshot(home)
                    reapplied = run_render(home, "codex", "mantis", "--prefix", str(prefix), restricted=True)
                    self.assertEqual(reapplied.returncode, 0, reapplied.stderr)
                    self.assertEqual(snapshot(home), before)

    def test_default_codex_rules_do_not_gain_restricted_session_instructions(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            result = run_render(home, "codex", "mantis")
            self.assertEqual(result.returncode, 0, result.stderr)
            body = (home / ".codex/AGENTS.md").read_text()
            self.assertNotIn("toolkit-doctor", body)
            self.assertNotIn("orca-ide", body)

    def test_restricted_upgrade_preserves_commands_order_and_trust(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            codex = home / ".codex"
            codex.mkdir()
            config = codex / "config.toml"
            config.write_text('[hooks.state."example"]\nenabled = true\ntrusted_hash = "sha256:fixture"\n')
            marker = home / ".config/orca/.ls-lint.yml"
            marker.parent.mkdir(parents=True)
            marker.touch()
            first = run_render(home, "codex", "mantis")
            self.assertEqual(first.returncode, 0, first.stderr)
            path = codex / "hooks.json"
            data = json.loads(path.read_text())
            third_party = {"type": "command", "command": "/opt/operator/check"}
            for event in ("PreToolUse", "PostToolUse"):
                items = data["hooks"][event]
                command = items[0]["hooks"][0]["command"]
                self.assertTrue(command.endswith(f"--restricted-shell {home.resolve()}/prefix/bin/toolkit-doctor"))
                items[0]["hooks"].append(third_party)
                items.append({"matcher": "Bash", "hooks": [third_party]})
            path.write_text(json.dumps(data))
            hooks_before = path.read_bytes()
            marker.unlink()
            before = config.read_bytes()
            again = run_render(home, "codex", "mantis")
            self.assertEqual(again.returncode, 0, again.stderr)
            self.assertEqual(path.read_bytes(), hooks_before)
            self.assertEqual(config.read_bytes(), before)
            self.assertTrue(tomllib.loads(before.decode())["hooks"]["state"]["example"]["enabled"])

    def test_cross_prefix_upgrade_replaces_only_toolkit_hooks(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp).resolve()
            self.assertEqual(run_render(home, "codex", "mantis").returncode, 0)
            path = home / ".codex/hooks.json"
            self.assertFalse(path.with_name("config.toml").exists())
            data = json.loads(path.read_text())
            third_party = {"type": "command", "command": "/opt/other/bin/mantis-guard --phase pre --format codex"}
            original = data["hooks"]["PreToolUse"][0]["hooks"]
            self.assertNotIn("--restricted-shell", original[0]["command"])
            original.insert(0, third_party)
            original.append(original[-1].copy())
            path.write_text(json.dumps(data))
            other_prefix = home / "second-prefix"
            result = run_render(home, "codex", "mantis", "--prefix", str(other_prefix), restricted=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            hooks = json.loads(path.read_text())["hooks"]
            self.assertEqual(hooks["PreToolUse"][0]["hooks"][0], third_party)
            self.assertEqual(len(hooks["PreToolUse"][0]["hooks"]), 2)
            for event in ("PreToolUse", "PostToolUse"):
                command = hooks[event][0]["hooks"][-1]["command"]
                self.assertEqual(shlex.split(command)[0], str(other_prefix / "bin/mantis-guard"))
                self.assertEqual(shlex.split(command)[-1], str(other_prefix / "bin/toolkit-doctor"))

    def test_restricted_toml_fills_existing_destinations_only(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            codex = home / "custom"
            bot = home / ".orca/bots/one/.codex"
            unit = home / ".config/systemd/user/orca-serve.service"
            unit.parent.mkdir(parents=True)
            unit.touch()
            codex.mkdir()
            bot.mkdir(parents=True)
            originals = {
                codex / "config.toml": '# comment\r\napproval_policy = "never"\r\n'
                'sandbox_mode = "read-only"\r\n[ "features" ] # keep\r\nhooks = true\r\n[other]\r\nx = 1\r\n',
                codex / "fixture.config.toml": 'features.other = true\n',
                bot / "config.toml": 'features = { other = true }\n',
            }
            for path, body in originals.items():
                path.write_bytes(body.encode())
            first = run_render(home, "codex", "mantis", codex_home=codex)
            self.assertEqual(first.returncode, 0, first.stderr)
            before = snapshot(home)
            self.assertEqual(run_render(home, "codex", "mantis", codex_home=codex).returncode, 0)
            self.assertEqual(snapshot(home), before)
            self.assertTrue((codex / "hooks.json").is_file())
            self.assertFalse((home / ".codex").exists())
            expected = {"hooks": True, "code_mode": False, "code_mode_only": False, "shell_snapshot": False}
            for path in originals:
                parsed = tomllib.loads(path.read_text())
                self.assertIs(parsed["allow_login_shell"], False)
                self.assertEqual({key: parsed["features"][key] for key in expected}, expected)
            self.assertIn(b'[ "features" ] # keep\r\n', (codex / "config.toml").read_bytes())
            self.assertIn(b'sandbox_mode = "read-only"\r\n', (codex / "config.toml").read_bytes())

    def test_restricted_toml_preflight_rejects_all_writes(self) -> None:
        for invalid, location, diagnostic in (
            ("[broken", "profile", "TOML inválido"),
            ("[features]\nhooks = false", "bot", "features.hooks"),
            ('allow_login_shell = "fixture-value"', "bot", "allow_login_shell"),
        ):
            with self.subTest(location=location, diagnostic=diagnostic), tempfile.TemporaryDirectory() as tmp:
                home = Path(tmp)
                codex = home / ".codex"
                bot = home / ".orca/bots/example/.codex"
                codex.mkdir()
                bot.mkdir(parents=True)
                target = codex / "other.config.toml" if location == "profile" else bot / "config.toml"
                target.write_text(invalid)
                before = snapshot(home)
                result = run_render(home, "codex", "mantis", restricted=True)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(str(target), result.stderr)
                self.assertIn(diagnostic, result.stderr)
                self.assertNotIn("fixture-value", result.stderr)
                self.assertEqual(snapshot(home), before)

    def test_external_hooks_survive_install_reinstall_and_uninstall(self) -> None:
        for engine, rel, event, grouped in (
            ("codex", ".codex/hooks.json", "PreToolUse", True),
            ("claude", ".claude/settings.json", "PreToolUse", True),
            ("cursor", ".cursor/hooks.json", "preToolUse", False),
        ):
            with self.subTest(engine=engine), tempfile.TemporaryDirectory() as tmp:
                home = Path(tmp)
                path = home / rel
                path.parent.mkdir(parents=True)
                external = {
                    "type": "command",
                    "command": f"{home}/prefix/bin/user-hook codex",
                }
                managed = {
                    "type": "command",
                    "command": f"python3 -B {home}/prefix/bin/mantis-guard --phase pre",
                }
                group = {
                    "matcher": "Write",
                    "hooks": [external, managed],
                    "timeout": 77,
                }
                path.write_text(
                    json.dumps(
                        {"hooks": {event: [group] if grouped else [external, managed]}}
                    )
                )
                path.chmod(0o600)
                for extra in ((), (), ("--uninstall",)):
                    result = run_render(home, engine, "mantis", *extra)
                    self.assertEqual(result.returncode, 0, result.stderr)
                    entries = json.loads(path.read_text())["hooks"][event]
                    hooks = (
                        [h for g in entries for h in g["hooks"]] if grouped else entries
                    )
                    self.assertEqual(hooks.count(external), 1)
                    self.assertEqual(len(hooks), 1 if extra else 2)
                    if grouped:
                        self.assertEqual(entries[0], {**group, "hooks": [external]})
                    self.assertEqual(path.stat().st_mode & 0o777, 0o600)

    def test_complete_install_dry_run_creates_no_files_or_directories(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            result = subprocess.run(
                [
                    "sh",
                    str(REPO / "install/install.sh"),
                    "install",
                    "--profile",
                    "full",
                    "--agents",
                    "codex",
                    "--prefix",
                    str(home / "prefix"),
                    "--dry-run",
                    "--yes",
                ],
                env={"PATH": os.environ["PATH"], "HOME": str(home)},
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(list(home.rglob("*")), [])

    def test_managed_hook_prefix_with_symlink_alias(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            real = root / "real"
            real.mkdir()
            home = root / "alias"
            home.symlink_to(real, target_is_directory=True)
            path = home / ".codex/hooks.json"
            path.parent.mkdir()
            external = {"command": f"{home}/prefix/bin/user-hook codex"}
            managed = {
                "command": f"python3 -B {home}/prefix/bin/mantis-guard --phase pre"
            }
            path.write_text(
                json.dumps({"hooks": {"PreToolUse": [{"hooks": [external, managed]}]}})
            )
            result = run_render(home, "codex", "mantis", "--uninstall")
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(
                json.loads(path.read_text())["hooks"]["PreToolUse"],
                [{"hooks": [external]}],
            )

    def test_codex_mcp_preserves_user_servers_and_rejects_invalid_toml(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            path = home / ".codex/config.toml"
            path.parent.mkdir()
            original = '[mcp_servers.ast-grep]\ncommand = "existing-ast"\n[mcp_servers.code-graph]\ncommand = "existing-graph"\n'
            path.write_text(original)
            for extra in ((), (), ("--uninstall",)):
                result = run_render(home, "codex", "mcp", *extra)
                self.assertEqual(result.returncode, 0, result.stderr)
                servers = tomllib.loads(path.read_text())["mcp_servers"]
                self.assertEqual(servers["ast-grep"]["command"], "existing-ast")
                self.assertEqual(servers["code-graph"]["command"], "existing-graph")
                self.assertEqual("serena" in servers, not bool(extra))
            path.write_text("[invalid TOML")
            result = run_render(home, "codex", "mcp")
            self.assertEqual(result.returncode, 2)
            self.assertEqual(path.read_text(), "[invalid TOML")

    def test_codex_mcp_preserves_optional_server_inside_markers(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            self.assertEqual(run_render(home, "codex", "mcp").returncode, 0)
            path = home / ".codex/config.toml"
            memory = '[mcp_servers.user-memory]\nurl = "https://example.com/mcp"\n'
            path.write_text(
                path.read_text().replace(
                    "# END agent-code-toolkit", memory + "# END agent-code-toolkit"
                )
            )
            for extra in ((), (), ("--uninstall",)):
                result = run_render(home, "codex", "mcp", *extra)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(
                    tomllib.loads(path.read_text())["mcp_servers"]["user-memory"][
                        "url"
                    ],
                    "https://example.com/mcp",
                )

    def test_complete_install_rejects_invalid_config_before_copying(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            path = home / ".codex/config.toml"
            path.parent.mkdir()
            path.write_text("[invalid TOML")
            before = list(home.rglob("*"))
            result = subprocess.run(
                [
                    "sh",
                    str(REPO / "install/install.sh"),
                    "install",
                    "--profile",
                    "full",
                    "--agents",
                    "codex",
                    "--prefix",
                    str(home / "prefix"),
                    "--yes",
                ],
                env={"PATH": os.environ["PATH"], "HOME": str(home)},
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(list(home.rglob("*")), before)
            self.assertEqual(path.read_text(), "[invalid TOML")

    def test_generated_mantis_command_executes_shell_launcher(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            prefix = home / "prefix"
            shutil.copytree(REPO / "bin", prefix / "bin")
            shutil.copytree(
                REPO / "packages/mantis-guard",
                prefix / "lib/agent-code-toolkit/mantis-guard",
            )
            self.assertEqual(run_render(home, "codex", "mantis").returncode, 0)
            data = json.loads((home / ".codex/hooks.json").read_text())
            command = data["hooks"]["PreToolUse"][0]["hooks"][0]["command"]
            result = subprocess.run(
                shlex.split(command),
                cwd=home,
                input="{}",
                text=True,
                capture_output=True,
                check=False,
            )
            self.assertEqual(result.returncode, 0, result.stderr)

    def test_inventory_rebuild_without_other_clones(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            checkout = Path(tmp) / "toolkit"
            shutil.copytree(
                REPO,
                checkout,
                ignore=shutil.ignore_patterns(
                    ".git", ".venv", "node_modules", ".report", "__pycache__"
                ),
            )
            manifest = checkout / "manifest" / "inventory.json"
            before = manifest.read_bytes()
            result = subprocess.run(
                [
                    sys.executable,
                    "-B",
                    str(checkout / "scripts" / "build-inventory.py"),
                ],
                env={**os.environ, "HOME": tmp},
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(manifest.read_bytes(), before)

    def test_installed_only_still_rejects_modified_file(self) -> None:
        import hashlib

        with tempfile.TemporaryDirectory() as tmp:
            prefix = Path(tmp)
            target = prefix / "bin" / "code-check"
            target.parent.mkdir()
            target.write_bytes(b"original\n")
            manifest = prefix / "inventory.json"
            manifest.write_text(
                json.dumps(
                    {
                        "files": [
                            {
                                "path": "bin/code-check",
                                "sha256": hashlib.sha256(
                                    target.read_bytes()
                                ).hexdigest(),
                            }
                        ]
                    }
                )
            )
            command = [
                sys.executable,
                "-B",
                str(REPO / "install" / "verify.py"),
                "--prefix",
                tmp,
                "--manifest",
                str(manifest),
                "--installed-only",
            ]
            self.assertEqual(
                subprocess.run(command, capture_output=True, check=False).returncode, 0
            )
            target.write_bytes(b"modified\n")
            result = subprocess.run(
                command, capture_output=True, text=True, check=False
            )
            self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
            target.unlink()
            self.assertEqual(
                subprocess.run(command, capture_output=True, check=False).returncode, 1
            )

    def test_optional_mcp_remains_user_configured(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            config = home / ".claude.json"
            optional = {"command": "user-mcp", "args": ["--stdio"]}
            config.write_text(json.dumps({"mcpServers": {"user-mcp": optional}}))
            for extra in ((), (), ("--uninstall",)):
                result = run_render(home, "claude", "mcp", *extra)
                self.assertEqual(result.returncode, 0, result.stderr)
                servers = json.loads(config.read_text())["mcpServers"]
                self.assertEqual(servers["user-mcp"], optional)
                self.assertEqual(
                    set(servers),
                    {"user-mcp"} if extra else {"user-mcp", "ast-grep", "serena"},
                )

    def test_render_mantis_is_idempotent(self) -> None:
        for engine in ENGINES:
            with self.subTest(engine=engine), tempfile.TemporaryDirectory() as tmp:
                home = Path(tmp)
                first = run_render(home, engine, "mantis")
                self.assertEqual(first.returncode, 0, first.stderr)
                after_first = snapshot(home)
                second = run_render(home, engine, "mantis")
                self.assertEqual(second.returncode, 0, second.stderr)
                self.assertEqual(
                    after_first, snapshot(home), f"{engine}: render nao e idempotente"
                )

    def test_render_mcp_is_idempotent(self) -> None:
        for engine in ENGINES:
            with self.subTest(engine=engine), tempfile.TemporaryDirectory() as tmp:
                home = Path(tmp)
                first = run_render(home, engine, "mcp")
                self.assertEqual(first.returncode, 0, first.stderr)
                after_first = snapshot(home)
                second = run_render(home, engine, "mcp")
                self.assertEqual(second.returncode, 0, second.stderr)
                self.assertEqual(
                    after_first, snapshot(home), f"{engine}: MCP nao e idempotente"
                )
                if engine != "codex":
                    for path in home.rglob("*.json"):
                        json.loads(path.read_text(encoding="utf-8"))

    def test_rules_block_single_and_removed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            for engine in ENGINES:
                run_render(home, engine, "mantis")
            for path in config_files(home):
                if path.suffix != ".md" and path.suffix != ".mdc":
                    continue
                text = path.read_text(encoding="utf-8")
                self.assertLessEqual(
                    text.count("BEGIN agent-code-toolkit"), 1, str(path)
                )
                self.assertLessEqual(text.count("END agent-code-toolkit"), 1, str(path))
            for engine in ENGINES:
                removed = run_render(home, engine, "mantis", "--uninstall")
                self.assertEqual(removed.returncode, 0, removed.stderr)
            for path in config_files(home):
                if path.suffix in {".md", ".mdc"} and path.exists():
                    self.assertNotIn(
                        "BEGIN agent-code-toolkit", path.read_text(encoding="utf-8")
                    )

    def test_mcp_toml_single_table(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            self.assertEqual(run_render(home, "codex", "mcp").returncode, 0)
            self.assertEqual(run_render(home, "codex", "mcp").returncode, 0)
            text = (home / ".codex" / "config.toml").read_text(encoding="utf-8")
            self.assertEqual(text.count("[mcp_servers.ast-grep]"), 1)
            self.assertEqual(text.count("[mcp_servers.serena]"), 1)
            self.assertEqual(text.count("# BEGIN agent-code-toolkit"), 1)
            self.assertEqual(
                run_render(home, "codex", "mcp", "--uninstall").returncode, 0
            )
            text = (home / ".codex" / "config.toml").read_text(encoding="utf-8")
            self.assertNotIn("[mcp_servers.ast-grep]", text)

    def test_uninstall_on_clean_home_creates_nothing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            for engine in ENGINES:
                for mode in ("mantis", "mcp"):
                    result = run_render(home, engine, mode, "--uninstall")
                    self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(
                snapshot(home), {}, "uninstall nao deve criar configuracao"
            )

    def test_dry_run_writes_nothing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            for engine in ENGINES:
                for mode in ("mantis", "mcp"):
                    result = run_render(home, engine, mode, "--dry-run")
                    self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(snapshot(home), {}, "dry-run nao deve escrever arquivo")

    def test_invalid_json_fails_closed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            settings = home / ".claude" / "settings.json"
            settings.parent.mkdir(parents=True)
            settings.write_text("{ not json", encoding="utf-8")
            result = run_render(home, "claude", "mantis")
            self.assertEqual(result.returncode, 2)
            self.assertIn("Próximo passo:", result.stderr)
            self.assertEqual(settings.read_text(encoding="utf-8"), "{ not json")

    def test_mantis_init_typescript(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "repo"
            target.mkdir()
            result = subprocess.run(
                [
                    sys.executable,
                    "-B",
                    str(INIT),
                    str(target),
                    "--template",
                    "typescript",
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            for rel in (
                ".ls-lint.yml",
                "package.json",
                "eslint.config.mjs",
                ".prettierrc.json",
                "tsconfig.json",
                "sgconfig.yml",
                "src/modules/_template.ts",
                "tests/test_example.ts",
            ):
                self.assertTrue((target / rel).is_file(), rel)
            marker = target / "tests" / "test_example.ts"
            before = marker.read_bytes()
            subprocess.run(
                [
                    sys.executable,
                    "-B",
                    str(INIT),
                    str(target),
                    "--template",
                    "typescript",
                ],
                check=True,
                capture_output=True,
                text=True,
            )
            self.assertEqual(
                before, marker.read_bytes(), "init nao deve sobrescrever sem --force"
            )

    def test_guard_blocks_invalid_python_name(self) -> None:
        if shutil.which("ls-lint") is None:
            self.skipTest("ls-lint ausente no PATH")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / ".git").mkdir()
            (root / ".ls-lint.yml").write_text(
                "ls:\n  src:\n    .py: snake_case\n", encoding="utf-8"
            )
            payload = json.dumps(
                {
                    "tool_name": "write",
                    "tool_input": {"file_path": "src/BadName.py", "content": "x = 1\n"},
                }
            )
            bad = subprocess.run(
                [sys.executable, "-B", str(GUARD), "--phase", "pre"],
                input=payload,
                capture_output=True,
                text=True,
                cwd=root,
                check=False,
            )
            self.assertEqual(bad.returncode, 2, bad.stdout + bad.stderr)
            self.assertIn("ximo passo:", bad.stderr)
            good_payload = json.dumps(
                {
                    "tool_name": "write",
                    "tool_input": {
                        "file_path": "src/good_name.py",
                        "content": "x = 1\n",
                    },
                }
            )
            good = subprocess.run(
                [sys.executable, "-B", str(GUARD), "--phase", "pre"],
                input=good_payload,
                capture_output=True,
                text=True,
                cwd=root,
                check=False,
            )
            self.assertEqual(good.returncode, 0, good.stdout + good.stderr)

    def test_codex_patch_checks_repository_and_global_destinations(self) -> None:
        if shutil.which("ls-lint") is None:
            self.skipTest("ls-lint ausente no PATH")
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            repo = home / "repo"
            codex = home / ".codex"
            orca = home / ".config/orca"
            for path in (repo, codex, orca):
                path.mkdir(parents=True)
            (repo / ".git").mkdir()
            (repo / ".ls-lint.yml").write_text("ls:\n  .json: kebab-case\n", encoding="utf-8")
            assets = REPO / "install/assets/codex-orca"
            for root in (codex, orca):
                shutil.copyfile(assets / f"{root.name}.ls-lint.yml", root / ".ls-lint.yml")
            paths = [repo / "valid-name.json", codex / "AGENTS.md", orca / "valid-name.json"]

            def policy_denies(targets: list[Path]) -> bool:
                body = "".join(f"*** Add File: {path}\n+fixture\n" for path in targets)
                payload = json.dumps({
                    "tool_name": "apply_patch",
                    "tool_input": {"command": f"*** Begin Patch\n{body}*** End Patch\n"},
                })
                decision = subprocess.run(
                    [sys.executable, "-B", str(GUARD), "--format", "codex"],
                    input=payload, capture_output=True, text=True, cwd=repo, check=True,
                )
                output = json.loads(decision.stdout).get("hookSpecificOutput", {})
                return output.get("permissionDecision") == "deny"

            self.assertFalse(policy_denies(paths))
            for good in paths:
                bad = good.with_name(f"Bad_Name{good.suffix}")
                with self.subTest(path=bad):
                    self.assertTrue(policy_denies([*paths, bad]))
                    self.assertFalse(bad.exists())
            self.assertFalse(policy_denies([codex / "sessions/Runtime_Name.json"]))

    @unittest.skipUnless(os.environ.get("RUN_SIMILARITY") == "1", "RUN_SIMILARITY != 1")
    def test_similarity_python_fixture(self) -> None:
        fixture = REPO / "tests" / "fixtures" / "similarity"
        with tempfile.TemporaryDirectory() as tmp:
            result = subprocess.run(
                [
                    "uv",
                    "run",
                    "--project",
                    str(REPO / "packages" / "similarity-python"),
                    "ast-similarity",
                    "--target",
                    str(fixture),
                    "--output-dir",
                    tmp,
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("high_similarity", " ".join(os.listdir(tmp)))


if __name__ == "__main__":
    unittest.main(verbosity=2)
