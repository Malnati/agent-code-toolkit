"""Check the restricted Codex hook, installed MCPs and running Orca process."""

import json
import os
import re
import selectors
import shlex
import subprocess
import sys
import time
import tomllib
from pathlib import Path
from typing import Any

from codex_orca_runtime import expected_environment, process_environment, unit_state
from render_config import _codex_home  # pyright: ignore[reportImplicitRelativeImport]


def rpc(
    process: subprocess.Popen[bytes], requests: list[dict[str, Any]], *, seconds: int = 20,
) -> dict[str, Any]:
    assert process.stdin is not None and process.stdout is not None
    for request in requests:
        process.stdin.write(json.dumps(request).encode() + b"\n")
    process.stdin.flush()
    request_id = requests[-1]["id"]
    deadline = time.monotonic() + seconds
    pending = b""
    with selectors.DefaultSelector() as selector:
        selector.register(process.stdout, selectors.EVENT_READ)
        while selector.select(max(0, deadline - time.monotonic())):
            chunk = os.read(process.stdout.fileno(), 65536)
            if not chunk:
                break
            pending += chunk
            while b"\n" in pending:
                line, pending = pending.split(b"\n", 1)
                response = json.loads(line)
                if response.get("id") == request_id:
                    if "result" not in response:
                        raise ValueError(f"{requests[-1]['method']} recusado pelo servidor")
                    return response["result"]
            if time.monotonic() >= deadline:
                break
    raise ValueError(f"Sem resposta para {requests[-1]['method']}")


def verify_hooks(prefix: Path, codex: Path, trust: bool) -> None:
    guard = str(prefix / "bin/mantis-guard")
    expected = {
        event: shlex.join([
            guard, "--phase", phase, "--format", "codex",
            "--restricted-shell", str(prefix / "bin/toolkit-doctor"),
        ])
        for event, phase in (("preToolUse", "pre"), ("postToolUse", "post"), ("stop", "stop"))
    }
    request = {"id": 0, "method": "initialize", "params": {"clientInfo": {"name": "toolkit-doctor", "version": "1"}}}
    with subprocess.Popen(
        ["codex", "app-server"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
        env={**os.environ, "CODEX_HOME": str(codex)}, cwd=Path.home(),
    ) as process:
        try:
            rpc(process, [request])
            listing = rpc(process, [{"method": "initialized"}, {
                "id": 1, "method": "hooks/list", "params": {"cwds": [str(Path.home())]},
            }])
            managed = {}
            for entry in listing["data"]:
                for hook in entry["hooks"]:
                    event = hook.get("eventName")
                    if (
                        hook.get("sourcePath") == str(codex / "hooks.json")
                        and hook.get("command") == expected.get(event)
                        and event in expected and not hook.get("matcher")
                        and hook.get("async") is False
                    ):
                        managed[event] = hook
            if managed.keys() != expected.keys():
                raise ValueError("Hook restrito PreToolUse, PostToolUse ou Stop ausente no runtime Codex")

            edits = []
            for hook in managed.values():
                if hook["enabled"] and hook["trustStatus"] in {"trusted", "managed"}:
                    continue
                if not trust:
                    raise ValueError("hook MANTIS desativado ou sem confiança no runtime Codex")
                edits.append({
                    "keyPath": "hooks.state." + json.dumps(hook["key"], ensure_ascii=False),
                    "value": {"enabled": True, "trusted_hash": hook["currentHash"]},
                    "mergeStrategy": "upsert",
                })
            if edits:
                result = rpc(process, [{
                    "id": 2, "method": "config/batchWrite", "params": {
                        "edits": edits, "filePath": str(codex / "config.toml"),
                    },
                }])
                if result.get("status") != "ok":
                    raise ValueError("Codex não aplicou a configuração do hook")
        finally:
            process.terminate()


def verify_mcp(prefix: Path) -> None:
    launcher = prefix / "share/agent-code-toolkit/install/mcp_install.py"
    for server, expected in (("ast-grep", {"find_code"}), ("serena", {"serena_repl", "find_symbol"})):
        command = [sys.executable, "-B", str(launcher), "_launch-tool", server, str(prefix), "agent"]
        with subprocess.Popen(
            command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            start_new_session=True, cwd="/",
        ) as process:
            try:
                rpc(process, [{
                    "id": 0, "jsonrpc": "2.0", "method": "initialize", "params": {
                        "protocolVersion": "2024-11-05", "capabilities": {},
                        "clientInfo": {"name": "toolkit-doctor", "version": "1"},
                    },
                }])
                result = rpc(process, [
                    {"jsonrpc": "2.0", "method": "notifications/initialized"},
                    {"id": 1, "jsonrpc": "2.0", "method": "tools/list"},
                ])
                names = {item["name"] for item in result["tools"]}
                if not expected & names or "execute_shell_command" in names:
                    raise ValueError(f"{server}: ferramentas esperadas indisponíveis ou shell exposto")
            finally:
                process.terminate()
        print(f"MCP {server} respondeu a initialize e tools/list.")


def report_session_cli(prefix: Path, configured: str, search_path: str) -> bool:
    source = Path(__file__).resolve().parents[1] / "packages/mantis-guard/hook"
    if not source.is_dir():
        source = prefix / "lib/agent-code-toolkit/mantis-guard/hook"
    sys.path.insert(0, str(source))
    from orca_cli import resolve_orca_cli  # pyright: ignore[reportImplicitRelativeImport]

    selection = resolve_orca_cli(configured, search_path)
    if selection is None:
        print("CLI Orca da sessão: consulta indisponível (seleção rejeitada pelo hook).")
        return False
    selected, target = selection
    print(f"CLI Orca da sessão (caminho literal): {shlex.quote(selected)}")
    if selected != str(target):
        print(f"CLI Orca da sessão (origem): {str(target)!r}")
    print(f"CLI Orca da sessão (versão): {version(selected, env={**os.environ, 'PATH': search_path})}")
    return True


def version(executable: str, *, env: dict[str, str] | None = None) -> str:
    try:
        output = subprocess.check_output(
            [executable, "--version"], env=env, text=True, stderr=subprocess.DEVNULL, timeout=5,
        )
        if re.fullmatch(r"(?:orca(?:-ide|-dev)? )?\d+\.\d+\.\d+(?:[-+][\w.+-]+)?", output.strip()):
            return output.strip()
    except (OSError, ValueError, subprocess.SubprocessError):
        pass
    return "não comprovada"


def report_daemon(prefix: Path) -> bool:
    try:
        state = unit_state("/usr/bin/systemctl")
        print(f"Unidade Orca: {state['LoadState']} / {state['ActiveState']}")
        if state.get("FragmentPath"):
            print(f"Arquivo da unidade Orca: {state['FragmentPath']!r}")
        pid = int(state["MainPID"])
        if state["ActiveState"] != "active" or pid <= 0:
            print("Daemon Orca: PID, origem e versão indisponíveis sem um processo ativo.")
            return False
    except (KeyError, OSError, ValueError, subprocess.SubprocessError):
        print("Unidade Orca: estado indisponível no gerenciador de usuário.")
        return False

    print(f"Daemon Orca (PID principal): {pid}")
    proc = Path("/proc") / str(pid)
    daemon_version = "não comprovada"
    try:
        executable = (proc / "exe").readlink()
        print(f"Daemon Orca (executável): {str(executable)!r}")
        if executable.name.removesuffix(" (deleted)") in {"orca-ide", "orca-dev"}:
            daemon_version = version(str(proc / "exe"))
        elif executable.name == "node":
            # The packaged Linux launcher execs Node with the Orca CLI script.
            argv = (proc / "cmdline").read_bytes().split(b"\0", 2)
            script = Path(os.fsdecode(argv[1])) if len(argv) > 1 else Path()
            if script.is_absolute() and script.parts[-4:] == ("orcad", "out", "cli", "index.js"):
                print(f"Daemon Orca (script carregado): {str(script)!r}")
                manifest = script.parents[3] / "VERSION"
                if manifest.is_file():
                    for line in manifest.read_text(encoding="utf-8").splitlines():
                        if re.fullmatch(r"(?:orca|orcad) \d+\.\d+\.\d+(?:[-+][\w.+-]+)?", line):
                            print(f"Daemon Orca (versão no disco): {line}")
    except (OSError, ValueError):
        print("Daemon Orca: origem do processo parcialmente indisponível.")
    print(f"Daemon Orca (versão em execução): {daemon_version}")

    try:
        environment = process_environment(pid)
        if environment == expected_environment(Path.home(), prefix):
            print("PATH e AGENT_CODE_TOOLKIT_PREFIX do processo Orca validados.")
            return True
        print("Daemon Orca: PATH ou AGENT_CODE_TOOLKIT_PREFIX diverge da instalação.")
    except OSError:
        print("Daemon Orca: ambiente do processo indisponível.")
    return False


def main() -> int:
    prefix = Path(sys.argv[1])
    codex = _codex_home(Path.home())
    trust = sys.argv[2:] == ["--trust-installed-hooks"]
    if not trust:
        _, _, search_path, configured = sys.argv
        cli_ready = report_session_cli(prefix, configured, search_path)
        daemon_ready = report_daemon(prefix)
    try:
        verify_hooks(prefix, codex, trust=trust)
        if trust:
            return 0
        config = tomllib.loads((codex / "config.toml").read_text())
        if config["features"].get("hooks") is not True or config.get("allow_login_shell") is not False:
            raise ValueError("hooks ou política do shell desativados")
        for path in (codex, Path.home() / ".config/orca"):
            if not (path / ".ls-lint.yml").is_file():
                raise OSError(path)
        if not (codex / "AGENTS.md").is_file():
            raise OSError(codex / "AGENTS.md")
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as exc:
        print(f"Política Codex/Orca inválida: {exc}", file=sys.stderr)
        return 1
    print("Hooks restritos PreToolUse, PostToolUse e Stop ativos no runtime Codex. Políticas globais presentes.")

    try:
        verify_mcp(prefix)
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as exc:
        print(f"MCP indisponível: {exc}", file=sys.stderr)
        return 1

    return 0 if cli_ready and daemon_ready else 1


if __name__ == "__main__":
    sys.exit(main())
