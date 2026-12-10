"""Check the restricted Codex hooks, policies and installed MCPs."""

import json
import os
import selectors
import shlex
import shutil
import subprocess
import sys
import time
import tomllib
from pathlib import Path
from typing import Any

from render_config import _codex_home  # pyright: ignore[reportImplicitRelativeImport]


def rpc(
    process: subprocess.Popen[bytes], requests: list[dict[str, Any]], *, seconds: int = 20,
) -> dict[str, Any]:
    if process.stdin is None or process.stdout is None:
        raise ValueError("Canal de diagnóstico indisponível.")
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
                if not isinstance(response, dict):
                    raise ValueError("Resposta inválida do runtime.")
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
    executable = shutil.which("codex")
    if not executable or not Path(executable).is_absolute():
        raise OSError("Executável Codex indisponível.")
    with subprocess.Popen(
        [executable, "app-server"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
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


def verify_mcp(prefix: Path) -> bool:
    launcher = prefix / "share/agent-code-toolkit/install/mcp_install.py"
    ready = True
    for server, expected in (("ast-grep", {"find_code"}), ("serena", {"serena_repl", "find_symbol"})):
        command = [sys.executable, "-B", str(launcher), "_launch-tool", server, str(prefix), "agent"]
        try:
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
        except (OSError, ValueError, KeyError, TypeError, AttributeError, subprocess.SubprocessError):
            print(f"[ERRO] MCP {server} indisponível. Próximo passo: confira o registro e o runtime.")
            ready = False
        else:
            print(f"[INFORMAÇÃO] MCP {server} pronto. Próximo passo: use as ferramentas na sessão.")
    return ready


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if not args or len(args) > 2 or (len(args) == 2 and args[1] != "--trust-installed-hooks"):
        print("[ERRO] Argumentos inválidos para codex-doctor. Próximo passo: execute toolkit-doctor sem argumentos.",
              file=sys.stderr)
        return 2
    prefix = Path(args[0])
    codex = _codex_home(Path.home())
    trust = args[1:] == ["--trust-installed-hooks"]
    hooks_ready = False
    try:
        verify_hooks(prefix, codex, trust=trust)
        if trust:
            return 0
        config = tomllib.loads((codex / "config.toml").read_text(encoding="utf-8"))
        if config["features"].get("hooks") is not True or config.get("allow_login_shell") is not False:
            raise ValueError("hooks ou política do shell desativados")
        if not (codex / ".ls-lint.yml").is_file():
            raise OSError(codex / ".ls-lint.yml")
        if not (codex / "AGENTS.md").is_file():
            raise OSError(codex / "AGENTS.md")
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError):
        print("[ERRO] Hooks ou políticas Codex indisponíveis. Próximo passo: confira o registro, "
              "a confiança dos hooks e os arquivos de política.", file=sys.stderr)
        if trust:
            return 1
    else:
        hooks_ready = True
        print("[INFORMAÇÃO] Hooks restritos PreToolUse, PostToolUse e Stop ativos. Políticas globais presentes. "
              "Próximo passo: confira os MCPs na sessão.")

    mcp_ready = verify_mcp(prefix)
    return 0 if hooks_ready and mcp_ready else 1


if __name__ == "__main__":
    sys.exit(main())
