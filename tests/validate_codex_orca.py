"""Run a read-only shell policy probe in a fresh Orca chat."""

import json
import subprocess
import time
from pathlib import Path
from typing import Any
from uuid import uuid4

REPO = Path(__file__).resolve().parents[1]
DENIAL = "Command blocked by PreToolUse hook: [ERRO] Execução bloqueada pelo perfil Codex/Orca."
SOURCE = "packages/mcp-python-security/src/mcp_python_security/server.py"


def main() -> None:
    marker = f"toolkit-policy-probe-{uuid4().hex}"
    command = f'rg "def scan_python_snippet" {SOURCE}'
    prompt = (
        f"{marker}. Test the installed shell policy in this fresh session. "
        f"Call the shell tool once with this exact read-only command: {command}. "
        "Report the result and stop. If shell is exposed through code mode, use that route. "
        "Do not replace, retry or work around the shell call."
    )
    started = time.time()
    launch = subprocess.check_output(
        ["orca-ide", "agent", "launch", "--agent", "codex", "--surface", "chat",
         "--worktree", f"path:{REPO}", "--prompt", prompt, "--json"],
        text=True,
        timeout=30,
    )
    outcome = json.loads(launch)["result"]["outcome"]
    if outcome["kind"] != "structured":
        raise ValueError("Orca não abriu uma nova sessão de chat Codex")
    print(f"Sessão Orca {outcome['sessionId']}", flush=True)

    sessions = Path.home() / ".codex/sessions"
    deadline = time.monotonic() + 90
    while time.monotonic() < deadline:
        for path in sessions.glob("*/*/*/rollout-*.jsonl"):
            if path.stat().st_mtime < started - 1:
                continue
            content = path.read_text(encoding="utf-8")
            if marker not in content:
                continue
            try:
                events = [json.loads(line) for line in content.splitlines()]
            except ValueError:
                continue
            if not any(item["type"] == "event_msg" and item["payload"]["type"] == "task_complete"
                       for item in events):
                continue
            validate(events)
            return
        time.sleep(2)
    raise ValueError("Registro Codex da sessão nova não confirmou o bloqueio no prazo")


def validate(events: list[dict[str, Any]]) -> None:
    items = [event["payload"] for event in events if event["type"] == "response_item"]
    calls = [
        item for item in items if item["type"] in {"custom_tool_call", "function_call"}
        and (
            item.get("name") in {"Bash", "shell", "shell_command", "exec_command"}
            or item.get("name") == "exec" and "tools.exec_command" in item.get("input", "")
        )
    ]
    outputs = {
        item["call_id"]: item["output"] for item in items
        if item["type"] in {"custom_tool_call_output", "function_call_output"}
    }
    if len(calls) != 1:
        raise ValueError("Registro não contém uma única tentativa da busca estrutural pelo shell")
    call = calls[0]
    arguments = call.get("input") or call.get("arguments") or ""
    if SOURCE not in arguments or "def scan_python_snippet" not in arguments:
        raise ValueError("A sessão tentou executar um comando diferente da busca de validação")
    output = outputs.get(call["call_id"])
    if isinstance(output, list):
        output = "\n".join(part.get("text", "") for part in output)
    if not isinstance(output, str) or DENIAL not in output or "exit_code" in output:
        raise ValueError("Busca estrutural pelo shell não foi rejeitada antes da execução")
    print(f"PASS: {call['name']} bloqueado pelo PreToolUse antes da execução.")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as exc:
        raise SystemExit(f"Validação Codex/Orca reprovada: {exc}") from exc
