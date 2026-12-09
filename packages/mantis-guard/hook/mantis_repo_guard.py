#!/usr/bin/env python3
"""Guardrail deterministico fail-closed (PreToolUse / PostToolUse) para repositorios MANTIS.

A validação de nomes e lint ativa-se apenas em repositorios opt-in que possuam `.ls-lint.yml` na raiz (ou ancestral).
Valida nomes/diretorios com `ls-lint` antes da gravacao em disco (via arvore espelho
temporaria), checa Python em `stdin` com `ruff` e TypeScript com `prettier`,
e valida no `PostToolUse` com `ls-lint`, `ruff check`, `prettier`, `eslint` e
`ast-grep scan`. Ferramentas de TypeScript so entram quando o projeto declara a
respectiva configuracao; sem configuracao o projeto nao e reprovado.

Protocolo de saida:
  0  permitido (ou repositorio sem `.ls-lint.yml`)
  2  bloqueado fail-closed; diagnostico conciso no stderr terminando com `Próximo passo:`
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import re
import shlex
import stat
import shutil
import subprocess
import sys
import tempfile
import time
import tomllib
import unittest
from pathlib import Path
from typing import Any

from orca_cli import RESTRICTED_META, resolve_orca_cli

TIMEOUT_SECONDS = 15
STRUCTURAL_CLI = {"ast-grep", "sg", "semgrep", "comby", "grit", "gritql", "ruleguard"}
SHELL_PREFIXES = {"env", "sudo", "rtk", "command", "exec", "time", "nice", "nohup"}

WRITE_TOOL_NAMES = {
    "write",
    "edit",
    "multiedit",
    "write_file",
    "edit_file",
    "create",
    "create_file",
    "str_replace_editor",
    "apply_patch",
    "insert_edit_into_file",
    "replace_string_in_file",
    "multi_replace_string_in_file",
    "replace_file_content",
    "multi_replace_file_content",
    "write_to_file",
}

SHELL_TOOL_NAMES = {
    "bash",
    "run_command",
    "shell",
    "shell_command",
    "exec_command",
    "run_in_terminal",
    "powershell",
    "terminal",
    "sh",
}

REDIRECT_RE = re.compile(r"(?:^|\s)>>?\s*([^\s;|&<>]+)")
PATCH_PATH_RE = re.compile(r"^\*\*\*\s+(?:Add File|Update File|Move to):\s*(.+?)\s*$", re.MULTILINE)

TYPESCRIPT_SUFFIXES = {".ts", ".tsx"}
PRETTIER_CONFIG_NAMES = (
    ".prettierrc",
    ".prettierrc.json",
    ".prettierrc.json5",
    ".prettierrc.yml",
    ".prettierrc.yaml",
    ".prettierrc.js",
    ".prettierrc.cjs",
    ".prettierrc.mjs",
    "prettier.config.js",
    "prettier.config.cjs",
    "prettier.config.mjs",
)
ESLINT_CONFIG_NAMES = (
    "eslint.config.js",
    "eslint.config.mjs",
    "eslint.config.cjs",
    "eslint.config.ts",
    ".eslintrc",
    ".eslintrc.json",
    ".eslintrc.js",
    ".eslintrc.cjs",
    ".eslintrc.yml",
    ".eslintrc.yaml",
)


def _format_error(title: str, detail: str, next_step: str) -> str:
    message = f"ERRO DE PADRONIZACAO MANTIS: {title}\n"
    if detail.strip():
        snippet = "\n".join(detail.strip().splitlines()[:12])
        message += f"{snippet}\n"
    message += f"Próximo passo: {next_step}\n"
    return message


def _emit_decision(
    *,
    fmt: str,
    phase: str,
    error_message: str | None,
) -> int:
    if fmt == "antigravity":
        if phase == "pre":
            response = {"decision": "deny", "reason": error_message.strip()} if error_message else {"decision": "allow"}
        else:
            response = {}
            if error_message:
                sys.stderr.write(error_message)
        sys.stdout.write(json.dumps(response, ensure_ascii=False) + "\n")
        return 0

    if error_message is None:
        if fmt in {"cursor", "codex", "copilot"}:
            sys.stdout.write("{}\n")
        return 0

    clean_msg = error_message.strip()
    if fmt == "cursor":
        sys.stdout.write(
            json.dumps(
                {"permission": "deny", "agent_message": clean_msg, "user_message": clean_msg},
                ensure_ascii=False,
            )
            + "\n"
        )
        sys.stderr.write(error_message)
        return 2
    if fmt == "codex":
        if phase == "pre":
            body: dict[str, Any] = {
                "hookSpecificOutput": {
                    "hookEventName": "PreToolUse",
                    "permissionDecision": "deny",
                    "permissionDecisionReason": clean_msg,
                }
            }
        else:
            body = {"decision": "block", "reason": clean_msg}
        sys.stdout.write(json.dumps(body, ensure_ascii=False) + "\n")
        return 0
    if fmt == "copilot":
        if phase == "pre":
            body = {"permissionDecision": "deny", "permissionDecisionReason": clean_msg}
        else:
            body = {"additionalContext": clean_msg}
            sys.stderr.write(error_message)
        sys.stdout.write(json.dumps(body, ensure_ascii=False) + "\n")
        return 0

    sys.stderr.write(error_message)
    return 2


def _find_repo_root(start: Path) -> Path | None:
    current = start if start.is_dir() else start.parent
    try:
        resolved = current.resolve()
    except OSError:
        resolved = current
    for candidate in (resolved, *resolved.parents):
        if (candidate / ".ls-lint.yml").is_file():
            return candidate
        if (candidate / ".git").exists():
            return None
    return None


def _resolve_tool_name(payload: dict[str, Any]) -> str:
    raw = (
        payload.get("tool_name")
        or payload.get("toolName")
        or payload.get("tool")
        or payload.get("name")
        or ""
    )
    name = str(raw).strip().lower()
    if name:
        return name
    if isinstance(payload.get("command"), str) and payload["command"].strip():
        return "shell"
    if isinstance(payload.get("file_path"), str) and payload["file_path"].strip():
        return "edit"
    return ""


def _resolve_tool_input(payload: dict[str, Any]) -> dict[str, Any]:
    raw: Any = (
        payload.get("tool_input")
        or payload.get("toolArgs")
        or payload.get("arguments")
        or payload.get("input")
    )
    if isinstance(raw, str) and raw.strip():
        try:
            parsed = json.loads(raw)
            if isinstance(parsed, dict):
                return {str(k): v for k, v in parsed.items()}
        except ValueError:
            return {"patch": raw}
    if isinstance(raw, dict):
        return {str(k): v for k, v in raw.items()}
    fallback: dict[str, Any] = {}
    for key in ("command", "file_path", "path", "content", "patch"):
        if key in payload:
            fallback[key] = payload[key]
    return fallback


RESTRICTED_DENIAL = (
    "A chamada não foi executada no perfil restrito. "
    "Próximo passo: confira nesta sessão quais ferramentas e permissões estão disponíveis."
)
RESTRICTED_SEARCH = (
    "A busca literal não foi executada. Próximo passo: limite a busca literal a arquivos textuais "
    "regulares e explícitos, sem redirecionamento ou composição. Para código, confira nesta sessão "
    "o MCP ast-grep para padrões sintáticos ou Serena para símbolos e referências."
)
RESTRICTED_ORCA = (
    "[AVISO] A consulta Orca não foi executada. Próximo passo: use o caminho literal da sessão e somente "
    "status, worktree ps, agent list, repo list, orchestration run-current ou skills get <id>, "
    "com --json opcional."
)
ORCA_QUERIES = {("status",), ("worktree", "ps"), ("agent", "list"),
                ("repo", "list"), ("orchestration", "run-current")}
WORKSPACE_SLUG = re.compile(r"[A-Za-z0-9][A-Za-z0-9-]{0,38}/[A-Za-z0-9_.-]{1,100}")
ORCA_SKILL_ID = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,127}")
SECURITY_CLI = {"bandit", "ruff", "semgrep", "pip-audit", "trivy", "gitleaks", "checkov", "oxlint"}

# Schema verified against the pinned ast-grep-mcp distribution.
AST_GREP_EVIDENCE = Path(__file__).with_name("ast-grep-router-evidence.json")
AST_GREP_EXAMPLE = {
    "project_folder": "/projeto-ficticio", "pattern": "def exemplo(): pass", "language": "python",
}


def _read_local_evidence(path: Path, limit: int) -> bytes:
    if not path.is_file():
        raise ValueError("not a regular file")
    with path.open("rb") as stream:
        data = stream.read(limit + 1)
    if len(data) > limit:
        raise ValueError("oversized evidence")
    return data


def _ast_grep_example_available(cwd: Path, doctor: Path) -> bool:
    """Verify local registration and the version that supplied the example schema."""
    try:
        prefix = doctor.parent.parent.resolve(strict=True)
        home = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex").expanduser()
        config = (home / "config.toml").resolve(strict=True)
        workspace = cwd.resolve(strict=True)
        for root in (workspace, *workspace.parents):
            other = root / ".codex/config.toml"
            if (other.exists() or other.is_symlink()) and other != config:
                return False
        settings = tomllib.loads(_read_local_evidence(config, 256 << 10).decode())
        if "profile" in settings or "profiles" in settings or os.environ.get("CODEX_PROFILE"):
            return False
        entry = settings.get("mcp_servers", {}).get("ast-grep", {})
        helper = prefix / "share/agent-code-toolkit/install/mcp_install.py"
        if (
            set(entry) - {"command", "args", "enabled", "enabled_tools", "disabled_tools"}
            or entry.get("enabled", True) is not True
            or entry.get("enabled_tools", ["find_code"]) != ["find_code"]
            or entry.get("disabled_tools", []) != []
            or entry.get("args") != ["-B", str(helper), "_launch-tool", "ast-grep", str(prefix), "agent"]
        ):
            return False
        command = Path(entry["command"])
        if not command.is_absolute() or command.resolve(strict=True) != Path(sys.executable).resolve(strict=True):
            return False
        distribution = json.loads(_read_local_evidence(AST_GREP_EVIDENCE, 16 << 10))
        toolkit = helper.parent.parent
        for relative, digest in distribution["install_files"].items():
            path = toolkit / relative
            if path.resolve(strict=True) != path or hashlib.sha256(
                _read_local_evidence(path, 512 << 10)
            ).hexdigest() != digest:
                return False

        machine = platform.machine()
        arch = {"aarch64": "arm64", "amd64": "x86_64"}.get(machine, machine)
        release = distribution["runtimes"][f"{platform.system()}-{arch}"]
        runtime = prefix / "share/agent-code-toolkit/state/mcp-dependencies/ast-grep" / release
        source = runtime / "source/main.py"
        return (
            all(path.resolve(strict=True) == path for path in (runtime, source))
            and _read_local_evidence(runtime / "ready", 80).strip() == release.encode()
            and all(path.is_file() and os.access(path, os.X_OK)
                    for path in (runtime / "venv/bin/python", runtime / "bin/ast-grep"))
            and hashlib.sha256(_read_local_evidence(source, 128 << 10)).hexdigest() == distribution["source"]
        )
    except (AttributeError, KeyError, OSError, TypeError, ValueError, RuntimeError):
        return False


def _orca_query_allowed(executable: str, flags: list[str], configured: str) -> bool:
    query = tuple(flags[:-1] if flags[-1:] == ["--json"] else flags)
    skill = len(query) == 3 and query[:2] == ("skills", "get") and ORCA_SKILL_ID.fullmatch(query[2])
    if query not in ORCA_QUERIES and not skill:
        return False
    search_path = os.environ.get("TOOLKIT_HOOK_PATH", os.environ.get("PATH", os.defpath))
    selection = resolve_orca_cli(configured, search_path)
    if selection is None:
        return False
    selected, target = selection
    if executable == selected:
        return True
    if executable == "orca" or executable != Path(configured).name:
        return False
    called = resolve_orca_cli(executable, search_path)
    return called is not None and called[1] == target


def _restricted_diagnosis(words: list[str], cwd: Path, doctor: Path, orca: str) -> str:
    if not words:
        return RESTRICTED_DENIAL
    tool = Path(words[0]).name
    flags = words[1:]
    if tool in {"orca", "orca-ide", "orca-dev", Path(orca).name}:
        return RESTRICTED_ORCA
    if tool in STRUCTURAL_CLI - {"semgrep"} or tool == "tree-sitter" and flags[:1] == ["query"] or (
        tool in {"rg", "grep"} and any("$$$" in arg for arg in flags)
    ):
        reason = (
            "A busca por padrão sintático não foi executada. Próximo passo: confira nesta sessão "
            "se o MCP ast-grep oferece busca por padrão ou regra."
        )
        if _ast_grep_example_available(cwd, doctor):
            reason += " Exemplo fictício de find_code: " + json.dumps(AST_GREP_EXAMPLE, ensure_ascii=False) + "."
        return reason
    if tool in {"ctags", "etags", "cscope"}:
        return (
            "A consulta por símbolo ou referência não foi executada. Próximo passo: confira nesta "
            "sessão se Serena oferece a navegação semântica necessária."
        )
    if tool in SECURITY_CLI:
        reason = (
            "A análise não foi executada. Próximo passo: confira nesta sessão uma ferramenta de "
            "segurança que cubra a mesma linguagem, artefato e operação."
        )
        if tool in {"trivy", "gitleaks", "checkov", "oxlint"}:
            return reason + " Para release TypeScript, imagem ou contêiner, confira o gate e seu escopo declarado."
        if tool == "bandit":
            if len(flags) == 1 and not flags[0].startswith("-") and Path(flags[0]).suffix in {".py", ".pyi"}:
                return reason + " Para arquivo Python, verifique scan_python_file."
            if len(flags) == 2 and flags[0] == "-r" and not flags[1].startswith("-") and not Path(flags[1]).suffix:
                return reason + " Para análise estática de projeto Python, verifique o escopo de scan_python_project."
        return reason
    if tool in {"rg", "grep", "find"}:
        return RESTRICTED_SEARCH
    if tool in {"git", "systemctl", "toolkit-doctor"}:
        return (
            f"A chamada a {tool} não foi executada. Próximo passo: confira as consultas permitidas "
            "neste perfil."
        )
    return (
        "A chamada de um comando não reconhecido não foi executada. Próximo passo: confira "
        "as ferramentas disponíveis nesta sessão para a operação pretendida."
    )


def _diagnostic_words(command: str) -> list[str]:
    """Identify a command for explanation only; never use these tokens to authorize."""
    lexer = shlex.shlex(command, posix=True, punctuation_chars="();|&<>\n")
    lexer.whitespace = " \t\r"
    lexer.whitespace_split = True
    lexer.commenters = ""
    segment: list[str] = []
    try:
        for token in lexer:
            if token and all(char in "();|&<>\n" for char in token):
                if segment and segment[0] != "cd":
                    break
                segment.clear()
            elif segment or not (
                Path(token).name in SHELL_PREFIXES
                or re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", token)
                or token.startswith("-")
            ):
                segment.append(token)
    except ValueError:
        pass
    return segment


def _worktree_root(cwd: Path) -> Path | None:
    base = cwd.resolve(strict=True)
    return next((path for path in (base, *base.parents) if (path / ".git").exists()), None)


def _restricted_targets(args: dict[str, Any]) -> set[str]:
    paths = {path for path, _ in _extract_write_targets(args)}
    patch = args.get("patch") or args.get("input") or args.get("command")
    if isinstance(patch, str):
        paths.update(re.findall(r"^\*\*\* Delete File:[ \t]*(.+)$", patch, flags=re.MULTILINE))
    edits = args.get("edits")
    if isinstance(edits, list):
        for item in edits:
            if isinstance(item, dict):
                paths.update(path for path, _ in _extract_write_targets(item))
    return {path.strip() for path in paths if path.strip()}


def _restricted_preflight(payload: dict[str, Any], cwd: Path, doctor: Path) -> str | None:
    name = _resolve_tool_name(payload)
    if name in {"write_stdin", "functions.exec", "functions_exec", "exec", "local_shell",
                "mcp__serena__execute_shell_command"}:
        return RESTRICTED_DENIAL
    args = _resolve_tool_input(payload)
    if name in WRITE_TOOL_NAMES:
        paths = _restricted_targets(args)
        home = Path.home()
        try:
            root = _worktree_root(cwd) or _find_repo_root(cwd)
            if root is None or not paths:
                return RESTRICTED_DENIAL
            prefix = doctor.parent.parent.resolve()
            codex = Path(os.environ.get("CODEX_HOME") or home / ".codex").expanduser().resolve()
            protected = {home / ".serena/serena_config.yml", home / ".config/systemd/user/orca-serve.service"}
            for path in paths:
                raw = cwd / path
                target = raw.resolve()
                if (
                    not target.is_relative_to(root)
                    or target == root
                    or target.is_relative_to(prefix)
                    or target.is_relative_to(codex)
                    or target in protected
                    or ".git" in raw.parts
                    or ".git" in target.relative_to(root).parts
                    or target.parent.name == ".codex" and target.name in {"config.toml", "hooks.json"}
                    or "orca-serve.service.d" in target.parts
                ):
                    return RESTRICTED_DENIAL
        except (OSError, RuntimeError, ValueError):
            return RESTRICTED_DENIAL
        return None
    if name not in SHELL_TOOL_NAMES:
        return None

    if set(args) - {"command", "cmd", "CommandLine", "workdir", "yield_time_ms",
                    "max_output_tokens", "login", "tty"}:
        return RESTRICTED_DENIAL
    if args.get("tty") or args.get("login"):
        return RESTRICTED_DENIAL
    command_keys = {"cmd", "command", "CommandLine"} & args.keys()
    if len(command_keys) != 1:
        return RESTRICTED_DENIAL
    command = args[next(iter(command_keys))]
    if not isinstance(command, str) or len(command) > 65536:
        return RESTRICTED_DENIAL
    orca = os.environ.get("ORCA_CLI_COMMAND", "orca-ide")
    if RESTRICTED_META.search(command):
        return _restricted_diagnosis(_diagnostic_words(command), cwd, doctor, orca)
    try:
        words = shlex.split(command)
    except ValueError:
        return _restricted_diagnosis(_diagnostic_words(command), cwd, doctor, orca)
    if not words:
        return RESTRICTED_DENIAL
    executable, *flags = words
    if executable == str(doctor) and flags[:1] == ["--workspace"]:
        if (len(flags) == 4 and WORKSPACE_SLUG.fullmatch(flags[1]) and flags[2] == "--path"
                and flags[3] and not flags[3].startswith("-") and shutil.which(executable) == str(doctor)):
            return None
        return ("[AVISO] Diagnóstico de workspace recusado. Próximo passo: use o caminho literal de "
                "toolkit-doctor com --workspace organização/repo --path diretório-relativo.")
    if executable in {str(doctor), "toolkit-doctor"} and not flags:
        return None if shutil.which(executable) == str(doctor) else RESTRICTED_DENIAL
    if Path(executable).name in {"orca", "orca-ide", "orca-dev", Path(orca).name}:
        return None if _orca_query_allowed(executable, flags, orca) else RESTRICTED_ORCA

    tool = Path(executable).name
    system_tool = f"/usr/bin/{tool}"
    if executable not in {tool, system_tool, f"/bin/{tool}"}:
        return _restricted_diagnosis(words, cwd, doctor, orca)
    located = shutil.which(executable)
    if located is None:
        return _restricted_diagnosis(words, cwd, doctor, orca)
    try:
        binary = Path(located).resolve()
    except (OSError, ValueError, RuntimeError):
        return _restricted_diagnosis(words, cwd, doctor, orca)
    # Codex prepends its bundled ripgrep to PATH, including in the hook process.
    bundled_rg = tool == "rg" and binary.match("*/codex-path/rg") and (
        (binary.parent.parent / "bin/codex").is_file() or (binary.parent.parent / "codex/codex").is_file()
    )
    if binary != Path(system_tool) and not bundled_rg:
        return _restricted_diagnosis(words, cwd, doctor, orca)

    if tool == "git" and flags in (
        ["--no-pager", "branch", "--list"], ["branch", "--show-current"], ["remote", "-v"],
        ["rev-parse", "--show-toplevel"], ["rev-parse", "HEAD"], ["--no-pager", "log", "-1", "--oneline"],
    ):
        return None
    if tool == "systemctl" and flags in (
        ["--user", "status", "--no-pager", "orca-serve.service"],
        ["--user", "is-active", "orca-serve.service"],
        ["--user", "show", "orca-serve.service", "--property=MainPID", "--value"],
    ):
        return None
    if tool == "rg" and os.environ.get("RIPGREP_CONFIG_PATH"):
        if flags[:1] != ["--no-config"]:
            return RESTRICTED_SEARCH
        flags = flags[1:]
    if tool not in {"rg", "grep"} or len(flags) < 4 or flags[:2] != ["-F", "--"]:
        return _restricted_diagnosis(words, cwd, doctor, orca)

    workdir = args.get("workdir", cwd)
    if not isinstance(workdir, (str, Path)):
        return RESTRICTED_SEARCH
    base = cwd / workdir
    for operand in flags[3:]:
        if operand.startswith("-"):
            return RESTRICTED_SEARCH
        path = base / operand
        try:
            resolved = path.resolve(strict=True)
            if not resolved.is_file() or any(
                item.suffix.lower() not in {".md", ".rst", ".adoc", ".log"} for item in (path, resolved)
            ):
                return RESTRICTED_SEARCH
        except (OSError, RuntimeError, ValueError):
            return RESTRICTED_SEARCH
    return None


def _mcp_preflight(payload: dict[str, Any]) -> str | None:
    if _resolve_tool_name(payload) not in SHELL_TOOL_NAMES:
        return None
    args = _resolve_tool_input(payload)
    command = args.get("command", args.get("CommandLine", args.get("cmd")))
    bad_input = "[ERRO] Comando do hook ausente ou inválido. Próximo passo: confira a integração e reenvie a chamada."
    if not isinstance(command, str) or not command.strip():
        return bad_input
    try:
        lexer = shlex.shlex(command, posix=True, punctuation_chars="();|&\n")
        lexer.whitespace = " \t\r"
        lexer.whitespace_split = True
        tokens = list(lexer)
    except ValueError:
        return bad_input
    segment: list[str] = []
    for token in [*tokens, ";"]:
        if token and not all(char in "();|&\n" for char in token):
            segment.append(token)
            continue
        while segment and (
            Path(segment[0]).name in SHELL_PREFIXES
            or segment[0].startswith("-")
            or re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", segment[0])
        ):
            segment.pop(0)
        if not segment:
            continue
        tool, *flags = segment
        segment.clear()
        name = Path(tool).name
        structural = name in STRUCTURAL_CLI or (name == "tree-sitter" and flags[:1] == ["query"])
        if (structural and flags not in (["--help"], ["--version"])) or (
            name in {"grep", "egrep", "rg", "ag", "ack"} and any("$$$" in arg for arg in flags)
        ):
            return (
                "[ERRO] A busca estrutural via shell não foi executada. "
                "Próximo passo: faça uma nova chamada ao MCP ast-grep "
                "(find_code ou find_code_by_rule). Se estiver indisponível, "
                "confira o registro com mcp doctor e não repita via shell."
            )
    return None


def _extract_write_targets(tool_input: dict[str, Any]) -> list[tuple[str, str | None]]:
    targets: list[tuple[str, str | None]] = []
    content_val = tool_input.get("content")
    if not isinstance(content_val, str):
        content_val = tool_input.get("Content") if isinstance(tool_input.get("Content"), str) else None
    if content_val is None and isinstance(tool_input.get("file_text"), str):
        content_val = tool_input["file_text"]

    for key in ("file_path", "path", "Path", "target_file", "TargetFile", "filePath"):
        val = tool_input.get(key)
        if isinstance(val, str) and val.strip():
            targets.append((val.strip(), content_val))
            break

    patch_text = tool_input.get("patch") or tool_input.get("input") or tool_input.get("command")
    if isinstance(patch_text, str) and "*** " in patch_text:
        for match in PATCH_PATH_RE.finditer(patch_text):
            dest = match.group(1).strip()
            if dest:
                targets.append((dest, None))

    edits = tool_input.get("edits")
    if isinstance(edits, list) and not targets:
        for item in edits:
            if isinstance(item, dict):
                item_dict: dict[str, Any] = {str(k): v for k, v in item.items()}
                p = item_dict.get("file_path") or item_dict.get("path")
                if isinstance(p, str) and p.strip():
                    targets.append((p.strip(), None))
    return targets


def _extract_shell_targets(command: str) -> list[tuple[str, bool]]:
    """Extrai (caminho, is_dir) de comandos shell simples que criam/movem caminhos."""
    results: list[tuple[str, bool]] = []
    segments = re.split(r"(?:&&|\|\||;|\n)", command)
    for segment in segments:
        seg = segment.strip()
        if not seg:
            continue
        for match in REDIRECT_RE.finditer(seg):
            dest = match.group(1).strip("'\"")
            if dest and not dest.startswith("/dev/") and not dest.startswith("&"):
                results.append((dest, False))
        try:
            tokens = shlex.split(seg)
        except ValueError:
            continue
        if not tokens:
            continue
        cmd = Path(tokens[0]).name
        args = [tok for tok in tokens[1:] if not tok.startswith("-")]
        if cmd == "touch":
            for arg in args:
                results.append((arg, False))
        elif cmd == "mkdir":
            for arg in args:
                results.append((arg, True))
        elif cmd in {"mv", "cp"} and len(args) >= 2:
            results.append((args[-1], False))
        elif cmd == "tee" and args:
            for arg in args:
                results.append((arg, False))
    return results


def _to_repo_relative(raw_path: str, cwd: Path, repo_root: Path) -> Path | None:
    candidate = Path(raw_path)
    if not candidate.is_absolute():
        candidate = cwd / candidate
    try:
        resolved = candidate.resolve(strict=False)
        root_resolved = repo_root.resolve(strict=False)
        return resolved.relative_to(root_resolved)
    except (OSError, ValueError):
        return None


def _run_subprocess(
    cmd: list[str],
    cwd: Path,
    stdin_text: str | None = None,
) -> tuple[int, str, str]:
    try:
        proc = subprocess.run(
            cmd,
            cwd=cwd,
            input=stdin_text,
            capture_output=True,
            text=True,
            timeout=TIMEOUT_SECONDS,
            check=False,
        )
        return proc.returncode, proc.stdout, proc.stderr
    except subprocess.TimeoutExpired:
        return (
            -1,
            "",
            f"tempo limite excedido ({TIMEOUT_SECONDS}s) ao executar {' '.join(cmd)}",
        )
    except OSError as exc:
        return -1, "", f"falha ao executar {' '.join(cmd)}: {exc}"


def _package_json_has_key(repo_root: Path, key: str) -> bool:
    package = repo_root / "package.json"
    if not package.is_file():
        return False
    try:
        data = json.loads(package.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return isinstance(data, dict) and key in data


def _has_prettier_config(repo_root: Path) -> bool:
    if _package_json_has_key(repo_root, "prettier"):
        return True
    return any((repo_root / name).is_file() for name in PRETTIER_CONFIG_NAMES)


def _has_eslint_config(repo_root: Path) -> bool:
    if _package_json_has_key(repo_root, "eslintConfig"):
        return True
    return any((repo_root / name).is_file() for name in ESLINT_CONFIG_NAMES)


def _validate_typescript_stdin_with_prettier(
    repo_root: Path,
    rel_path: Path,
    content: str,
) -> str | None:
    if rel_path.suffix not in TYPESCRIPT_SUFFIXES or not _has_prettier_config(repo_root):
        return None
    prettier_bin = shutil.which("prettier")
    if not prettier_bin:
        return _format_error(
            "binario obrigatorio `prettier` ausente no PATH.",
            f"Este repositorio declara configuracao Prettier e a validacao de {rel_path} exige `prettier`.",
            "instale com `npm i -D prettier` (ou `brew install prettier`) e reexecute a operacao.",
        )
    rc, out, err = _run_subprocess(
        [prettier_bin, "--check", "--stdin-filepath", str(rel_path), "--ignore-unknown"],
        cwd=repo_root,
        stdin_text=content,
    )
    if rc != 0:
        return _format_error(
            f"`prettier --check` reprovou o conteudo proposto para `{rel_path}`.",
            (out + "\n" + err).strip(),
            f"formate com `npx prettier --write {rel_path}` antes de gravar.",
        )
    return None


def _validate_typescript_files(repo_root: Path, ts_files: list[Path]) -> str | None:
    if not ts_files:
        return None
    if _has_prettier_config(repo_root):
        prettier_bin = shutil.which("prettier")
        if not prettier_bin:
            return _format_error(
                "binario obrigatorio `prettier` ausente no PATH.",
                "Validacao pos-gravacao de TypeScript exige `prettier`.",
                "instale com `npm i -D prettier` e rode `npx prettier --check .`.",
            )
        rc, out, err = _run_subprocess(
            [prettier_bin, "--check", *[str(p) for p in ts_files]],
            cwd=repo_root,
        )
        if rc != 0:
            return _format_error(
                "`prettier --check` detectou arquivos TypeScript fora do formato.",
                (out + "\n" + err).strip(),
                "rode `npx prettier --write` nos arquivos listados e valide de novo.",
            )
    if _has_eslint_config(repo_root):
        eslint_bin = shutil.which("eslint")
        if not eslint_bin:
            return _format_error(
                "binario obrigatorio `eslint` ausente no PATH.",
                "Este repositorio declara configuracao ESLint e a validacao de TypeScript exige `eslint`.",
                "instale com `npm i -D eslint` e rode `npx eslint .`.",
            )
        rc, out, err = _run_subprocess(
            [eslint_bin, *[str(p) for p in ts_files]],
            cwd=repo_root,
        )
        if rc != 0:
            return _format_error(
                "`eslint` detectou violacoes apos a gravacao.",
                (out + "\n" + err).strip(),
                "corrija os apontamentos do ESLint (`npx eslint --fix`) e valide de novo.",
            )
    return None


def _validate_paths_with_shadow_ls_lint(
    repo_root: Path,
    rel_targets: list[tuple[Path, bool]],
) -> str | None:
    if not rel_targets:
        return None
    ls_lint_bin = shutil.which("ls-lint")
    if not ls_lint_bin:
        return _format_error(
            "binario obrigatorio `ls-lint` ausente no PATH.",
            "Este repositorio declara `.ls-lint.yml` e exige validacao estrutural fail-closed.",
            "instale com `brew install ls-lint` e reexecute a operacao.",
        )

    with tempfile.TemporaryDirectory(prefix="mantis-shadow-") as tmp_dir:
        shadow = Path(tmp_dir)
        shutil.copy2(repo_root / ".ls-lint.yml", shadow / ".ls-lint.yml")
        for rel_path, is_dir in rel_targets:
            dest = shadow / rel_path
            if is_dir:
                dest.mkdir(parents=True, exist_ok=True)
            else:
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.touch()

        rc, out, err = _run_subprocess([ls_lint_bin], cwd=shadow)
        if rc != 0:
            detail = (out + "\n" + err).strip()
            return _format_error(
                "o caminho ou nome viola as regras de `.ls-lint.yml`.",
                detail,
                "ajuste o nome ou diretorio conforme `.ls-lint.yml` (e `AGENTS.md`) antes de gravar no disco.",
            )
    return None


def _validate_python_stdin_with_ruff(
    repo_root: Path,
    rel_path: Path,
    content: str,
) -> str | None:
    if rel_path.suffix != ".py":
        return None
    ruff_bin = shutil.which("ruff")
    if not ruff_bin:
        return _format_error(
            "binario obrigatorio `ruff` ausente no PATH.",
            f"Validacao de {rel_path} exige `ruff`.",
            "instale com `brew install ruff` e reexecute a operacao.",
        )
    rc, out, err = _run_subprocess(
        [ruff_bin, "check", "--force-exclude", "--stdin-filename", str(rel_path), "-"],
        cwd=repo_root,
        stdin_text=content,
    )
    if rc != 0:
        detail = (out + "\n" + err).strip()
        return _format_error(
            f"`ruff check` reprovou o conteudo proposto para `{rel_path}`.",
            detail,
            f"corrija os apontamentos do Ruff em `{rel_path}` "
            "(ex.: use pathlib.Path e imports absolutos) antes de gravar.",
        )
    return None


def _handle_pre(payload: dict[str, Any], cwd: Path) -> str | None:
    tool_name = _resolve_tool_name(payload)
    tool_input = _resolve_tool_input(payload)

    write_targets: list[tuple[str, str | None]] = []
    shell_targets: list[tuple[str, bool]] = []

    if tool_name in WRITE_TOOL_NAMES:
        write_targets = _extract_write_targets(tool_input)
    elif tool_name in SHELL_TOOL_NAMES:
        cmd_raw = tool_input.get("command") or tool_input.get("CommandLine") or ""
        if isinstance(cmd_raw, str) and cmd_raw.strip():
            shell_targets = _extract_shell_targets(cmd_raw)
    else:
        return None

    by_root: dict[Path, list[tuple[Path, bool, str | None]]] = {}
    for raw_path, is_dir, content in (
        [(path, False, text) for path, text in write_targets]
        + [(path, directory, None) for path, directory in shell_targets]
    ):
        target = (cwd / raw_path).resolve()
        root = _find_repo_root(target)
        if root is not None:
            by_root.setdefault(root, []).append((target.relative_to(root), is_dir, content))

    for root, targets in by_root.items():
        error = _validate_paths_with_shadow_ls_lint(root, [(path, directory) for path, directory, _ in targets])
        if error is not None:
            return error
        for path, _, content in targets:
            if content is not None:
                error = _validate_python_stdin_with_ruff(root, path, content)
                if error is None:
                    error = _validate_typescript_stdin_with_prettier(root, path, content)
                if error is not None:
                    return error
    return None


def _handle_post(payload: dict[str, Any], cwd: Path) -> str | None:
    tool_name = _resolve_tool_name(payload)
    tool_input = _resolve_tool_input(payload)
    if tool_name not in WRITE_TOOL_NAMES and tool_name not in SHELL_TOOL_NAMES:
        return None

    write_targets = _extract_write_targets(tool_input) if tool_name in WRITE_TOOL_NAMES else []
    roots = {_find_repo_root((cwd / path).resolve()) for path, _ in write_targets}
    if not write_targets:
        roots.add(_find_repo_root(cwd))
    for root in sorted(root for root in roots if root is not None):
        error = _validate_post_write(root, cwd, write_targets)
        if error is not None:
            return error
    return None


def _validate_post_write(repo_root: Path, cwd: Path, write_targets: list[tuple[str, str | None]]) -> str | None:
    ls_lint_bin = shutil.which("ls-lint")
    if not ls_lint_bin:
        return _format_error(
            "binario obrigatorio `ls-lint` ausente no PATH.",
            "Validacao pos-gravacao exige `ls-lint`.",
            "instale com `brew install ls-lint` e rode `ls-lint` na raiz do repositorio.",
        )

    rc, out, err = _run_subprocess([ls_lint_bin], cwd=repo_root)
    if rc != 0:
        return _format_error(
            "`ls-lint` detectou violacao de estrutura ou nomenclatura no repositorio.",
            (out + "\n" + err).strip(),
            "renomeie ou mova o arquivo conforme `.ls-lint.yml` e execute `ls-lint` para confirmar.",
        )

    py_files: list[Path] = []
    ts_files: list[Path] = []
    for raw_path, _ in write_targets:
        rel = _to_repo_relative(raw_path, cwd, repo_root)
        if rel is None or not (repo_root / rel).is_file():
            continue
        if rel.suffix == ".py":
            py_files.append(rel)
        elif rel.suffix in TYPESCRIPT_SUFFIXES:
            ts_files.append(rel)

    if py_files:
        ruff_bin = shutil.which("ruff")
        if not ruff_bin:
            return _format_error(
                "binario obrigatorio `ruff` ausente no PATH.",
                "Validacao pos-gravacao de arquivos Python exige `ruff`.",
                "instale com `brew install ruff` e rode `ruff check`.",
            )
        # `--force-exclude` faz o ruff honrar `extend-exclude` do pyproject.toml
        # mesmo com caminho explicito. Sem ela, os espelhos em `snapshots/`, que
        # a configuracao do repositorio exclui de proposito, ficam ilegivelmente
        # reprovados e nenhum deles pode mais ser editado.
        rc, out, err = _run_subprocess(
            [ruff_bin, "check", "--force-exclude", *[str(p) for p in py_files]],
            cwd=repo_root,
        )
        if rc != 0:
            return _format_error(
                "`ruff check` detectou violacoes apos a gravacao.",
                (out + "\n" + err).strip(),
                "execute `ruff check --fix` ou corrija os apontamentos manualmente e valide de novo.",
            )

    err_msg = _validate_typescript_files(repo_root, ts_files)
    if err_msg is not None:
        return err_msg

    scan_files = py_files + ts_files
    sg_bin = shutil.which("ast-grep")
    if scan_files and sg_bin and (repo_root / "sgconfig.yml").is_file():
        rc, out, err = _run_subprocess(
            [sg_bin, "scan", *[str(p) for p in scan_files]],
            cwd=repo_root,
        )
        if rc != 0:
            return _format_error(
                "`ast-grep scan` detectou violacao de invariante sintatico.",
                (out + "\n" + err).strip(),
                "ajuste o codigo conforme `.rules/ast-grep-rules.yml` e reexecute `ast-grep scan`.",
            )
    return None


MAX_CHECK_BYTES = 64 << 20
CHECK_SECONDS = 12
CHECK_RULES = {"ls-lint", "ast-grep", "ruff", "prettier"}


def _git_paths(root: Path, *args: str, timeout: float) -> list[bytes]:
    # Only index/tree enumeration; never ask Git to compare the worktree using clean filters.
    result = subprocess.run(
        ["/usr/bin/git", "-c", "core.fsmonitor=false", "-C", str(root), *args],
        env={"PATH": os.defpath, "HOME": str(root), "GIT_CONFIG_NOSYSTEM": "1",
             "GIT_CONFIG_GLOBAL": os.devnull, "GIT_OPTIONAL_LOCKS": "0"},
        stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
        timeout=timeout, check=True,
    )
    if len(result.stdout) > 4 << 20:
        raise ValueError("git inventory")
    return result.stdout.rstrip(b"\0").split(b"\0") if result.stdout else []


def _changed_paths(root: Path, remaining: Any) -> set[Path]:
    staged = _git_paths(
        root, "diff", "--cached", "--name-only", "--no-renames", "--no-ext-diff",
        "--no-textconv", "-z", "--", timeout=remaining(),
    )
    untracked = _git_paths(root, "ls-files", "--others", "--exclude-standard", "-z", timeout=remaining())
    changed = {Path(os.fsdecode(raw)) for raw in staged + untracked}
    budget = MAX_CHECK_BYTES
    for entry in _git_paths(root, "ls-files", "--stage", "-z", timeout=remaining()):
        remaining()
        metadata, raw = entry.split(b"\t", 1)
        mode, oid, stage = metadata.split()
        rel = Path(os.fsdecode(raw))
        if stage != b"0" or rel.is_absolute() or ".." in rel.parts:
            raise ValueError("git index")
        path = root / rel
        if mode == b"160000":  # A submodule has its own worktree.
            continue
        if not path.resolve().is_relative_to(root) or not path.exists() or path.is_symlink():
            changed.add(rel)
            continue
        info = path.stat()
        if not stat.S_ISREG(info.st_mode):
            raise ValueError("non-regular changed path")
        budget -= info.st_size
        if budget < 0:
            raise ValueError("git budget")
        data = _read_local_evidence(path, info.st_size)
        algo = "sha1" if len(oid) == 40 else "sha256"
        blob = b"blob " + str(len(data)).encode() + b"\0" + data
        if hashlib.new(algo, blob, usedforsecurity=False).hexdigest().encode() != oid or (
            (mode == b"100755") != bool(info.st_mode & stat.S_IXUSR)
        ):
            changed.add(rel)
    return changed


def _restricted_validate(payload: dict[str, Any], cwd: Path, checker: Path, phase: str) -> str | None:
    deadline = time.monotonic() + CHECK_SECONDS

    def remaining() -> float:
        left = deadline - time.monotonic()
        if left <= 0:
            raise TimeoutError
        return left

    incomplete = "Validação incompleta (code-check, .). Próximo passo: confira as dependências e repita code-check."
    if phase == "post" and _resolve_tool_name(payload) not in WRITE_TOOL_NAMES:
        return None
    try:
        worktree = _worktree_root(cwd)
        root = worktree or _find_repo_root(cwd)
        if root is None:
            return None
        marker = root / ".ls-lint.yml"
        if phase == "stop":
            if not marker.exists() and worktree is None:
                return None
            if worktree is None:
                return incomplete
            if not marker.exists() and not _git_paths(
                root, "ls-files", "-z", "--", ".ls-lint.yml", timeout=remaining(),
            ) and not _git_paths(root, "diff", "--cached", "--name-only", "--no-ext-diff", "--no-textconv",
                "-z", "--", ".ls-lint.yml", timeout=remaining()):
                return None
            paths = _changed_paths(root, remaining)
        else:
            raw_paths = _restricted_targets(_resolve_tool_input(payload))
            candidates = (cwd / path for path in raw_paths)
            paths = {(path.parent.resolve() / path.name).relative_to(root) for path in candidates}
            if not marker.exists() and Path(".ls-lint.yml") not in paths:
                return None
        if not paths:
            return None
        if any(path.is_absolute() or ".." in path.parts or ".git" in path.parts for path in paths):
            return incomplete
        safe_path = os.pathsep.join(item for item in os.get_exec_path()
                                    if Path(item).is_absolute() and not Path(item).resolve().is_relative_to(root))
        result = subprocess.run(
            [str(checker), "--hook", str(root), "--", *sorted(str(path) for path in paths)],
            cwd=checker.parent, env={"PATH": safe_path, "HOME": str(Path.home())},
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            text=True, timeout=remaining(), check=False,
        )
        if result.returncode == 0 and not result.stdout:
            return None
        if result.returncode not in {1, 2}:
            return incomplete
        diagnostics = []
        for line in result.stdout.splitlines()[:8]:
            rule, _, filename = line.partition(" ")
            checker_name, _, code = rule.partition(":")
            if (checker_name not in CHECK_RULES or (code and not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", code))
                    or (filename != "." and Path(filename) not in paths)):
                return incomplete
            path = json.dumps(filename, ensure_ascii=True)
            diagnostics.append(f"{rule} ({path})")
        if result.returncode == 2:
            return ("Validação incompleta: " + ", ".join(diagnostics) + ". Próximo passo: "
                    "confira as dependências ou configurações e repita code-check.") if diagnostics else incomplete
        if diagnostics:
            return "MANTIS: " + ", ".join(diagnostics) + ". Próximo passo: corrija e repita code-check."
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError):
        return incomplete
    return incomplete


def _restricted_feedback(phase: str, payload: dict[str, Any], diagnostic: str | None) -> int:
    response: dict[str, Any] = {}
    if diagnostic:
        if phase == "stop" and payload.get("stop_hook_active") is False:
            response = {"decision": "block", "reason": diagnostic}
        else:
            response = {"systemMessage": diagnostic}
            if phase == "post":
                response["hookSpecificOutput"] = {"hookEventName": "PostToolUse", "additionalContext": diagnostic}
    print(json.dumps(response, ensure_ascii=False))
    return 0


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Guardrail fail-closed MANTIS (PreToolUse/PostToolUse).")
    parser.add_argument("--phase", choices=("pre", "post", "stop"), default="pre")
    parser.add_argument("--format", choices=("stderr", "cursor", "codex", "copilot", "antigravity"), default="stderr")
    parser.add_argument("--cwd", default="")
    parser.add_argument("--restricted-shell", type=Path, metavar="DOCTOR")
    parser.add_argument("--self-test", action="store_true")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    if args.self_test:
        return self_test()
    restricted = args.format == "codex" and args.restricted_shell is not None
    restricted_pre = args.phase == "pre" and restricted

    raw_stdin = sys.stdin.read()
    if not raw_stdin.strip():
        payload: dict[str, Any] = {}
    else:
        try:
            loaded = json.loads(raw_stdin)
        except ValueError as exc:
            if restricted and not restricted_pre:
                return _restricted_feedback(args.phase, {}, "Validação incompleta (evento, .). "
                                            "Próximo passo: confira a integração do hook.")
            err_msg = _format_error(
                "payload JSON invalido recebido pelo hook.",
                str(exc),
                "verifique a integracao do hook no motor e envie JSON valido na entrada padrao.",
            )
            return _emit_decision(
                fmt=args.format, phase=args.phase, error_message=RESTRICTED_DENIAL if restricted_pre else err_msg,
            )
        if not isinstance(loaded, dict):
            if restricted and not restricted_pre:
                return _restricted_feedback(args.phase, {}, "Validação incompleta (evento, .). "
                                            "Próximo passo: confira a integração do hook.")
            err_msg = _format_error(
                "payload JSON do hook deve ser um objeto.",
                f"tipo recebido: {type(loaded).__name__}",
                "ajuste o wrapper do hook para serializar um objeto JSON.",
            )
            return _emit_decision(fmt=args.format, phase=args.phase, error_message=err_msg)
        payload = {str(k): v for k, v in loaded.items()}

    if args.format == "antigravity":
        call = payload.get("toolCall")
        if not isinstance(call, dict) or not isinstance(call.get("name"), str) or not isinstance(call.get("args"), dict):
            return _emit_decision(fmt=args.format, phase=args.phase, error_message=(
                "[ERRO] Chamada do hook inválida. Próximo passo: confira toolCall no Antigravity."
            ))
        payload = {"tool_name": call["name"], "tool_input": call["args"], "cwd": payload.get("cwd")}

    cwd_str = args.cwd or str(payload.get("cwd") or "") or os.getcwd()
    cwd = Path(cwd_str)

    if restricted_pre:
        err_msg = _restricted_preflight(payload, cwd, args.restricted_shell)
    elif restricted and args.restricted_shell:
        return _restricted_feedback(args.phase, payload, _restricted_validate(
            payload, cwd, args.restricted_shell.with_name("code-check"), args.phase,
        ))
    elif args.phase == "pre":
        err_msg = _mcp_preflight(payload) or _handle_pre(payload, cwd)
    else:
        err_msg = _handle_post(payload, cwd)
    return _emit_decision(fmt=args.format, phase=args.phase, error_message=err_msg)


# BEGIN concise-test-summary -- copia versionada; a paridade entre todas as
# copias e conferida por tests/test_concise_test_summary.py. Nao edite um lado
# so. Sem anotacao de tipo e com os imports dentro das funcoes de proposito: o
# O terminal recebe contagens e identificadores de teste, nunca trace bruto.
def run_concise(label=None, rerun=None, cases=None, argv=None):
    """Roda as suites e imprime somente o relatorio final. Devolve 0 ou 1.

    `cases` aceita uma sequencia de classes, uma `TestSuite` ja montada, ou
    `None` para descobrir tudo no modulo `__main__` (substituto direto do runner
    padrao). `label` e `rerun` sao o nome da etapa e o comando exato que repete
    a execucao; sem eles, ambos saem do script em execucao.
    """
    import io
    import os
    import sys
    import unittest

    script = sys.argv[0] or "<script>"
    label = label or os.path.basename(script) or script
    rerun = rerun or f"python3 -B {script}"
    loader = unittest.defaultTestLoader
    if cases is None:
        suite = loader.loadTestsFromModule(sys.modules["__main__"])
    elif isinstance(cases, unittest.TestSuite):
        suite = cases
    else:
        suite = unittest.TestSuite(loader.loadTestsFromTestCase(case) for case in cases)
    result = unittest.TextTestRunner(stream=io.StringIO(), verbosity=0).run(suite)
    counts = (
        f"{result.testsRun} teste(s), {len(result.failures)} falha(s), "
        f"{len(result.errors)} erro(s), {len(result.skipped)} ignorado(s)"
    )
    if result.wasSuccessful():
        print(f"[LOG] {label}: PASS ({counts}). Próximo passo: nenhuma ação adicional.")
        return 0
    failed = ", ".join(case.id() for case, _ in [*result.failures, *result.errors])
    print(f"[ERRO] {label}: FAIL ({counts}; {failed}). Próximo passo: revise os casos listados e reexecute {rerun}.", file=sys.stderr)
    return 1
# END concise-test-summary


def self_test() -> int:
    class _SelfTests(unittest.TestCase):
        def test_extracts_shell_targets(self) -> None:
            found = _extract_shell_targets("mkdir -p src/modules/users && touch src/modules/users/user_service.py")
            self.assertEqual(
                [("src/modules/users", True), ("src/modules/users/user_service.py", False)],
                found,
            )

        def test_noop_without_ls_lint_yml(self) -> None:
            with tempfile.TemporaryDirectory(prefix="mantis-self-") as tmp:
                root = Path(tmp)
                (root / ".git").mkdir()
                self.assertIsNone(_find_repo_root(root))

        def test_detects_prettier_config_from_package_json(self) -> None:
            with tempfile.TemporaryDirectory(prefix="mantis-self-") as tmp:
                root = Path(tmp)
                (root / "package.json").write_text('{"prettier": {"semi": false}}', encoding="utf-8")
                self.assertTrue(_has_prettier_config(root))
                self.assertFalse(_has_eslint_config(root))

        def test_detects_eslint_config_file(self) -> None:
            with tempfile.TemporaryDirectory(prefix="mantis-self-") as tmp:
                root = Path(tmp)
                (root / "eslint.config.mjs").write_text("export default [];\n", encoding="utf-8")
                self.assertTrue(_has_eslint_config(root))
                self.assertFalse(_has_prettier_config(root))

    return run_concise(
        label="mantis_repo_guard.py --self-test",
        rerun="python3 -B hooks/mantis_repo_guard.py --self-test",
        cases=(_SelfTests,),
        argv=[],
    )


if __name__ == "__main__":
    raise SystemExit(main())
