#!/usr/bin/env python3
"""Renderiza configuracao idempotente do toolkit nos seis motores de agente.

Modos:

- ``mantis`` (padrao): registra/remova o guardrail MANTIS e o bloco de regras.
- ``mcp``: registra/remova os servidores MCP ast-grep, serena e mcp-genui
  (este ultimo apenas quando o binario estiver disponivel).

Toda escrita e atomica, com backup datado, e apenas entradas gerenciadas pelo
prefixo do toolkit sao removidas antes de recriar. Arquivo JSON invalido falha
fechado em vez de ser sobrescrito. ``--dry-run`` imprime o plano sem escrever.
"""
from __future__ import annotations

import argparse
import json
import os
import shlex
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

BEGIN_MARKER = "<!-- BEGIN agent-code-toolkit -->"
END_MARKER = "<!-- END agent-code-toolkit -->"
TOML_BEGIN = "# BEGIN agent-code-toolkit"
TOML_END = "# END agent-code-toolkit"

RULES_BODY = """<!-- BEGIN agent-code-toolkit -->
## Toolkit de codigo dos agentes

- Analise de duplicidade: rode `analyze-similarity --target <repo> --output-dir <repo>/.report/similarity`
  antes de criar funcoes, classes, hooks ou servicos novos.
- Nomes e estrutura: siga o `.ls-lint.yml` do repositorio; o guardrail MANTIS
  bloqueia nomes fora do padrao antes da gravacao quando `.ls-lint.yml` existe.
- Python: `ruff check` e `basedpyright`; TypeScript: `prettier --check` e `eslint`
  quando o projeto declara a configuracao correspondente.
- Busca estrutural: use o servidor MCP `ast-grep`; nao use busca textual para
  localizar definicoes, chamadas, imports ou assinaturas.
- Memoria entre sessoes: consulte `ai-memory` antes de propor arquitetura e
  registre apenas conhecimento duravel quando o usuario pedir.
<!-- END agent-code-toolkit -->"""

AST_GREP_MCP_COMMIT = "51d5a23f025c73c02032a98748dc06942548c5e1"
SERENA_COMMIT = "46f5dca7a0847be965bee988b4efa3ca14cedb3b"


def _log(message: str) -> None:
    print(message)


def _warn(message: str) -> None:
    print(f"AVISO: {message}", file=sys.stderr)


def _die(message: str, next_step: str) -> int:
    print(f"ERRO: {message}", file=sys.stderr)
    print(f"Proximo passo: {next_step}", file=sys.stderr)
    return 2


def _backup(path: Path) -> None:
    if not path.is_file():
        return
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    backup = path.with_name(f"{path.name}.bak.{stamp}")
    shutil.copy2(path, backup)
    _log(f"backup: {backup}")


def _write_text(path: Path, text: str, dry_run: bool) -> None:
    if dry_run:
        _log(f"[dry-run] escrever {path}")
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.is_file() and path.read_text(encoding="utf-8") == text:
        return
    _backup(path)
    tmp = path.with_name(f".{path.name}.tmp")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(path)


def _load_json(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except ValueError as exc:
        raise ValueError(f"JSON invalido em {path}: {exc}") from exc
    if not isinstance(data, dict):
        raise ValueError(f"JSON invalido em {path}: a raiz precisa ser objeto")
    return data


def _write_json(path: Path, data: dict[str, Any], dry_run: bool) -> None:
    _write_text(path, json.dumps(data, indent=2, ensure_ascii=False) + "\n", dry_run)


def _guard_command(prefix: Path, phase: str, fmt: str) -> str:
    guard = prefix / "bin" / "mantis-guard"
    suffix = "" if fmt == "stderr" else f" --format {fmt}"
    return f"python3 -B {shlex.quote(str(guard))} --phase {phase}{suffix}"


def _is_managed(value: Any, prefix: Path) -> bool:
    text = json.dumps(value, ensure_ascii=False) if not isinstance(value, str) else value
    return str(prefix) in text or "agent-code-toolkit" in text


def _strip_managed(items: list[Any], prefix: Path) -> list[Any]:
    return [item for item in items if not _is_managed(item, prefix)]


def _upsert_text_block(path: Path, body: str, dry_run: bool) -> None:
    current = path.read_text(encoding="utf-8") if path.is_file() else ""
    if BEGIN_MARKER in current and END_MARKER in current:
        start = current.index(BEGIN_MARKER)
        end = current.index(END_MARKER, start) + len(END_MARKER)
        updated = current[:start] + body + current[end:]
    else:
        separator = "" if not current or current.endswith("\n") else "\n"
        updated = current + separator + ("\n" if current else "") + body + "\n"
    _write_text(path, updated, dry_run)


def _remove_text_block(path: Path, dry_run: bool) -> None:
    if not path.is_file():
        return
    current = path.read_text(encoding="utf-8")
    if BEGIN_MARKER not in current or END_MARKER not in current:
        return
    start = current.index(BEGIN_MARKER)
    end = current.index(END_MARKER, start) + len(END_MARKER)
    while end < len(current) and current[end] == "\n":
        end += 1
    _write_text(path, current[:start] + current[end:], dry_run)


def _remove_opencode_plugin(config: dict[str, Any], marker: str) -> None:
    plugins = config.get("plugin")
    if isinstance(plugins, list):
        config["plugin"] = [entry for entry in plugins if marker not in str(entry)]


# --------------------------------------------------------------------------
# MANTIS por motor
# --------------------------------------------------------------------------


def _mantis_claude(home: Path, prefix: Path, uninstall: bool, dry_run: bool) -> list[Path]:
    path = home / ".claude" / "settings.json"
    if uninstall and not path.is_file():
        return [path]
    data = _load_json(path)
    hooks = data.setdefault("hooks", {})
    for event, phase in (("PreToolUse", "pre"), ("PostToolUse", "post")):
        groups = _strip_managed(list(hooks.get(event, [])), prefix)
        if not uninstall:
            groups.append(
                {
                    "matcher": "Write|Edit|MultiEdit|Bash|NotebookEdit",
                    "hooks": [
                        {
                            "type": "command",
                            "command": _guard_command(prefix, phase, "stderr"),
                            "timeout": 15,
                        }
                    ],
                }
            )
        hooks[event] = groups
    _write_json(path, data, dry_run)
    return [path]


def _mantis_codex(home: Path, prefix: Path, uninstall: bool, dry_run: bool) -> list[Path]:
    path = home / ".codex" / "hooks.json"
    if uninstall and not path.is_file():
        return [path]
    data = _load_json(path)
    hooks = data.setdefault("hooks", {})
    for event, phase in (("PreToolUse", "pre"), ("PostToolUse", "post")):
        groups = _strip_managed(list(hooks.get(event, [])), prefix)
        if not uninstall:
            groups.append(
                {
                    "matcher": "",
                    "hooks": [
                        {
                            "type": "command",
                            "command": _guard_command(prefix, phase, "codex"),
                            "statusMessage": "Valida padroes MANTIS do repositorio",
                            "timeout": 15,
                        }
                    ],
                }
            )
        hooks[event] = groups
    _write_json(path, data, dry_run)
    return [path]


def _mantis_cursor(home: Path, prefix: Path, uninstall: bool, dry_run: bool) -> list[Path]:
    path = home / ".cursor" / "hooks.json"
    if uninstall and not path.is_file():
        return [path]
    data = _load_json(path)
    data.setdefault("version", 1)
    hooks = data.setdefault("hooks", {})
    for event, phase in (("preToolUse", "pre"), ("postToolUse", "post")):
        entries = _strip_managed(list(hooks.get(event, [])), prefix)
        if not uninstall:
            entry: dict[str, Any] = {
                "command": _guard_command(prefix, phase, "cursor"),
                "timeout": 15,
            }
            if phase == "pre":
                entry["failClosed"] = True
            entries.append(entry)
        hooks[event] = entries
    _write_json(path, data, dry_run)
    return [path]


def _mantis_copilot(home: Path, prefix: Path, uninstall: bool, dry_run: bool) -> list[Path]:
    path = home / ".copilot" / "hooks" / "mantis-guard.json"
    if uninstall:
        if not path.is_file():
            return [path]
        data = _load_json(path)
        hooks = data.setdefault("hooks", {})
        for event, phase in (("PreToolUse", "pre"), ("PostToolUse", "post")):
            hooks[event] = _strip_managed(list(hooks.get(event, [])), prefix)
        _write_json(path, data, dry_run)
        return [path]
    data: dict[str, Any] = {"version": 1, "hooks": {"PreToolUse": [], "PostToolUse": []}}
    for event, phase in (("PreToolUse", "pre"), ("PostToolUse", "post")):
        data["hooks"][event].append(
            {
                "type": "command",
                "bash": _guard_command(prefix, phase, "copilot"),
                "timeoutSec": 15,
            }
        )
    _write_json(path, data, dry_run)
    return [path]


def _mantis_gemini(home: Path, prefix: Path, uninstall: bool, dry_run: bool) -> list[Path]:
    plugin_dir = home / ".gemini" / "config" / "plugins" / "mantis-guard"
    hooks_path = plugin_dir / "hooks.json"
    plugin_path = plugin_dir / "plugin.json"
    if uninstall:
        if dry_run:
            _log(f"[dry-run] remover {hooks_path} e {plugin_path}")
            return [hooks_path, plugin_path]
        if hooks_path.is_file():
            hooks_path.unlink()
        if plugin_path.is_file():
            plugin_path.unlink()
        if plugin_dir.is_dir() and not any(plugin_dir.iterdir()):
            plugin_dir.rmdir()
        return [hooks_path, plugin_path]
    hooks = {
        "mantis-guard": {
            "enabled": True,
            "PreToolUse": [
                {
                    "matcher": "write_file|edit_file|run_command",
                    "hooks": [
                        {
                            "type": "command",
                            "command": _guard_command(prefix, "pre", "stderr"),
                            "timeout": 15,
                        }
                    ],
                }
            ],
            "PostToolUse": [
                {
                    "matcher": "write_file|edit_file",
                    "hooks": [
                        {
                            "type": "command",
                            "command": _guard_command(prefix, "post", "stderr"),
                            "timeout": 15,
                        }
                    ],
                }
            ],
        }
    }
    plugin = {
        "name": "mantis-guard",
        "version": "1.1.0",
        "description": "Guardrail MANTIS fail-closed de nomes, lint e formato para Python e TypeScript.",
    }
    _write_json(hooks_path, hooks, dry_run)
    _write_json(plugin_path, plugin, dry_run)
    return [hooks_path, plugin_path]


def _mantis_opencode(home: Path, prefix: Path, uninstall: bool, dry_run: bool) -> list[Path]:
    config_path = home / ".config" / "opencode" / "opencode.json"
    plugin_path = prefix / "share" / "agent-code-toolkit" / "opencode" / "mantis-guard-plugin.js"
    if uninstall and not config_path.is_file():
        if plugin_path.is_file() and not dry_run:
            plugin_path.unlink()
        return [config_path, plugin_path]
    data = _load_json(config_path)
    _remove_opencode_plugin(data, "mantis-guard-plugin.js")
    if not uninstall:
        template = Path(__file__).resolve().parent / "assets" / "opencode" / "mantis-guard-plugin.js"
        source = template.read_text(encoding="utf-8") if template.is_file() else ""
        rendered = source.replace("__MANTIS_BIN__", str(prefix / "bin" / "mantis-guard"))
        _write_text(plugin_path, rendered, dry_run)
        plugins = data.get("plugin")
        if not isinstance(plugins, list):
            plugins = []
        plugins.append(f"file://{plugin_path}")
        data["plugin"] = plugins
    _write_json(config_path, data, dry_run)
    if uninstall and plugin_path.is_file() and not dry_run:
        plugin_path.unlink()
    return [config_path, plugin_path]


MANTIS_HANDLERS = {
    "claude": _mantis_claude,
    "codex": _mantis_codex,
    "cursor": _mantis_cursor,
    "copilot": _mantis_copilot,
    "gemini": _mantis_gemini,
    "opencode": _mantis_opencode,
}

RULES_FILES = {
    "claude": (".claude", "CLAUDE.md"),
    "codex": (".codex", "AGENTS.md"),
    "opencode": (".config/opencode", "AGENTS.md"),
    "copilot": (".copilot", "copilot-instructions.md"),
    "gemini": (".gemini", "GEMINI.md"),
}


def _render_rules(engine: str, home: Path, uninstall: bool, dry_run: bool) -> list[Path]:
    if engine == "cursor":
        path = home / ".cursor" / "rules" / "agent-code-toolkit.mdc"
        if uninstall:
            if path.is_file():
                if dry_run:
                    _log(f"[dry-run] remover {path}")
                else:
                    path.unlink()
            return [path]
        body = (
            "---\n"
            "description: Toolkit de codigo dos agentes (similaridade, MANTIS, memoria)\n"
            "alwaysApply: false\n"
            "---\n\n" + RULES_BODY + "\n"
        )
        _write_text(path, body, dry_run)
        return [path]
    directory, filename = RULES_FILES[engine]
    path = home / directory / filename
    if uninstall:
        _remove_text_block(path, dry_run)
    else:
        _upsert_text_block(path, RULES_BODY, dry_run)
    return [path]


# --------------------------------------------------------------------------
# MCP por motor
# --------------------------------------------------------------------------


def _mcp_entries(home: Path, engine: str, prefix: Path) -> dict[str, dict[str, Any]]:
    ast_grep_source = f"git+https://github.com/ast-grep/ast-grep-mcp@{AST_GREP_MCP_COMMIT}"
    serena_source = f"git+https://github.com/oraios/serena@{SERENA_COMMIT}"
    context = "copilot-cli" if engine == "copilot" else "agent"
    entries: dict[str, dict[str, Any]] = {
        "ast-grep": {"command": "uvx", "args": ["--from", ast_grep_source, "ast-grep-server"]},
        "serena": {
            "command": "uvx",
            "args": [
                "--from",
                serena_source,
                "serena",
                "start-mcp-server",
                "--context",
                context,
                "--project-from-cwd",
                "--enable-web-dashboard",
                "false",
                "--open-web-dashboard",
                "false",
            ],
        },
    }
    genui = os.environ.get("GENUI_MCP_BIN")
    if not genui:
        candidate = home / ".local" / "share" / "mcp-genui" / "current" / ".venv" / "bin" / "mcp-genui"
        if candidate.is_file():
            genui = str(candidate)
    if genui:
        entry: dict[str, Any] = {"command": genui, "args": ["--transport", "stdio"]}
        contracts = os.environ.get("GENUI_CONTRACTS_DIR")
        if contracts:
            entry["env"] = {"GENUI_CONTRACTS_DIR": contracts, "GENUI_MCP_TRANSPORT": "stdio"}
        entries["mcp-genui"] = entry
    return entries


def _mcp_json_servers(
    path: Path, entries: dict[str, dict[str, Any]], prefix: Path, uninstall: bool, dry_run: bool
) -> list[Path]:
    if uninstall and not path.is_file():
        return [path]
    data = _load_json(path)
    servers = data.setdefault("mcpServers", {})
    for name in entries:
        servers.pop(name, None)
    if not uninstall:
        servers.update(entries)
    _write_json(path, data, dry_run)
    return [path]


def _mcp_opencode(
    path: Path, entries: dict[str, dict[str, Any]], prefix: Path, uninstall: bool, dry_run: bool
) -> list[Path]:
    if uninstall and not path.is_file():
        return [path]
    data = _load_json(path)
    mcp = data.setdefault("mcp", {})
    nested = isinstance(mcp.get("servers"), dict)
    target = mcp["servers"] if nested else mcp
    for name in entries:
        target.pop(name, None)
    if not uninstall:
        for name, entry in entries.items():
            item: dict[str, Any] = {
                "type": "local",
                "command": [entry["command"], *entry["args"]],
                "enabled": True,
            }
            if "env" in entry:
                item["environment"] = entry["env"]
            target[name] = item
    _write_json(path, data, dry_run)
    return [path]


def _mcp_copilot(
    path: Path, entries: dict[str, dict[str, Any]], prefix: Path, uninstall: bool, dry_run: bool
) -> list[Path]:
    if uninstall and not path.is_file():
        return [path]
    data = _load_json(path)
    servers = data.setdefault("mcpServers", {})
    for name in entries:
        servers.pop(name, None)
    if not uninstall:
        for name, entry in entries.items():
            item: dict[str, Any] = {
                "type": "local",
                "command": entry["command"],
                "args": list(entry["args"]),
                "tools": ["*"],
            }
            if "env" in entry:
                item["env"] = entry["env"]
            servers[name] = item
    _write_json(path, data, dry_run)
    return [path]


def _toml_string(value: str) -> str:
    return json.dumps(value, ensure_ascii=False)


def _mcp_codex(
    path: Path, entries: dict[str, dict[str, Any]], prefix: Path, uninstall: bool, dry_run: bool
) -> list[Path]:
    if uninstall and not path.is_file():
        return [path]
    current = path.read_text(encoding="utf-8") if path.is_file() else ""
    lines = current.splitlines()
    filtered: list[str] = []
    inside = False
    for line in lines:
        if line.strip() == TOML_BEGIN:
            inside = True
            continue
        if line.strip() == TOML_END:
            inside = False
            continue
        if not inside:
            filtered.append(line)
    outside = "\n".join(filtered)
    if not uninstall:
        for name in entries:
            if f"[mcp_servers.{name}]" in outside or f'[mcp_servers."{name}"]' in outside:
                _warn(f"{path}: secao [mcp_servers.{name}] ja existe; mantendo a versao do usuario")
        blocks: list[str] = []
        for name, entry in entries.items():
            if f"[mcp_servers.{name}]" in outside or f'[mcp_servers."{name}"]' in outside:
                continue
            args = ", ".join(_toml_string(arg) for arg in entry["args"])
            block = f"[mcp_servers.{name}]\ncommand = {_toml_string(entry['command'])}\nargs = [{args}]\n"
            if "env" in entry:
                pairs = ", ".join(
                    f"{key} = {_toml_string(value)}" for key, value in entry["env"].items()
                )
                block += f"env = {{ {pairs} }}\n"
            blocks.append(block)
        if blocks:
            while filtered and not filtered[-1].strip():
                filtered.pop()
            if filtered:
                filtered.append("")
            filtered.extend([TOML_BEGIN, *blocks, TOML_END])
    text = "\n".join(filtered).rstrip("\n") + "\n"
    _write_text(path, text, dry_run)
    return [path]


def _render_mcp(engine: str, home: Path, prefix: Path, uninstall: bool, dry_run: bool) -> list[Path]:
    entries = _mcp_entries(home, engine, prefix)
    if engine == "claude":
        return _mcp_json_servers(home / ".claude.json", entries, prefix, uninstall, dry_run)
    if engine == "cursor":
        return _mcp_json_servers(home / ".cursor" / "mcp.json", entries, prefix, uninstall, dry_run)
    if engine == "gemini":
        return _mcp_json_servers(home / ".gemini" / "settings.json", entries, prefix, uninstall, dry_run)
    if engine == "copilot":
        return _mcp_copilot(
            home / ".copilot" / "mcp-config.json", entries, prefix, uninstall, dry_run
        )
    if engine == "opencode":
        return _mcp_opencode(
            home / ".config" / "opencode" / "opencode.json", entries, prefix, uninstall, dry_run
        )
    return _mcp_codex(home / ".codex" / "config.toml", entries, prefix, uninstall, dry_run)


def _record_state(
    engine: str,
    mode: str,
    files: list[Path],
    state_dir: Path,
    uninstall: bool,
    dry_run: bool,
) -> None:
    state_path = state_dir / "managed.json"
    data = _load_json(state_path)
    record = data.setdefault(engine, {})
    if uninstall:
        record.pop(mode, None)
        if not record:
            data.pop(engine, None)
    else:
        record[mode] = [str(path) for path in files]
    if not data:
        if state_path.is_file() and not dry_run:
            state_path.unlink()
        return
    _write_json(state_path, data, dry_run)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Renderiza configuracao do agent-code-toolkit.")
    parser.add_argument("--engine", required=True, choices=sorted(MANTIS_HANDLERS))
    parser.add_argument("--mode", choices=("mantis", "mcp"), default="mantis")
    parser.add_argument("--prefix", required=True)
    parser.add_argument("--home", default=os.environ.get("HOME", ""))
    parser.add_argument("--uninstall", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)

    home = Path(args.home).expanduser().resolve()
    prefix = Path(args.prefix).expanduser().resolve()
    if not args.home:
        return _die("HOME nao definido", "defina HOME ou passe --home <diretorio>")

    try:
        if args.mode == "mantis":
            files = MANTIS_HANDLERS[args.engine](home, prefix, args.uninstall, args.dry_run)
            files += _render_rules(args.engine, home, args.uninstall, args.dry_run)
        else:
            files = _render_mcp(args.engine, home, prefix, args.uninstall, args.dry_run)
        _record_state(
            args.engine,
            args.mode,
            files,
            prefix / "share" / "agent-code-toolkit" / "state",
            args.uninstall,
            args.dry_run,
        )
    except ValueError as exc:
        return _die(str(exc), "corrija o arquivo JSON manualmente e reexecute o instalador")
    except OSError as exc:
        return _die(
            f"falha de escrita: {exc}",
            "verifique permissoes e espaco em disco, depois reexecute o instalador",
        )

    action = "removido" if args.uninstall else "configurado"
    _log(f"{args.engine}/{args.mode}: {action} ({len(files)} arquivo(s))")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
