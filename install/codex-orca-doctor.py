"""Check the restricted Codex hook, installed MCPs and running Orca process."""

import json
import os
import selectors
import shlex
import subprocess
import sys
import time
import tomllib
from pathlib import Path
from typing import Any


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
        for event, phase in (("preToolUse", "pre"), ("postToolUse", "post"))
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
                raise ValueError("PreToolUse restrito ou PostToolUse ausente no runtime Codex")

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
            if trust and tomllib.loads((codex / "config.toml").read_text()).get("allow_login_shell") is not False:
                edits.append({"keyPath": "allow_login_shell", "value": False, "mergeStrategy": "upsert"})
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


def main() -> int:
    prefix = Path(sys.argv[1])
    codex = Path.home() / ".codex"
    try:
        verify_hooks(prefix, codex, trust=sys.argv[2:] == ["--trust-installed-hooks"])
        if sys.argv[2:]:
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
    print("Hook restrito e PostToolUse ativos no runtime Codex. Políticas globais presentes.")

    try:
        verify_mcp(prefix)
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as exc:
        print(f"MCP indisponível: {exc}", file=sys.stderr)
        return 1

    try:
        pid = int(subprocess.check_output(
            ["/usr/bin/systemctl", "--user", "show", "orca-serve.service", "--property=MainPID", "--value"],
            text=True,
            timeout=10,
        ).strip())
        environment = (Path("/proc") / str(pid) / "environ").read_bytes().split(b"\x00")
        expected_path = str(prefix / "bin").encode()
        if not any(item.startswith(b"PATH=") and item[5:].split(b":")[0] == expected_path for item in environment):
            raise ValueError("PATH do processo sem o prefixo do toolkit")
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        print(f"Validação Orca pendente: {exc}. Confira o serviço e reinicie-o pelo terminal administrativo.",
              file=sys.stderr)
        return 1
    print("PATH do processo Orca validado.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
