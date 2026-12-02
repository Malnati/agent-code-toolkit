#!/usr/bin/env python3
"""Guardrail deterministico fail-closed (PreToolUse / PostToolUse) para repositorios MANTIS.

Ativa-se apenas em repositorios opt-in que possuam `.ls-lint.yml` na raiz (ou ancestral).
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
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any

TIMEOUT_SECONDS = 15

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

    patch_text = tool_input.get("patch") or tool_input.get("input")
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

    probe_path = cwd
    if write_targets:
        first = Path(write_targets[0][0])
        probe_path = first if first.is_absolute() else cwd / first
    elif shell_targets:
        first = Path(shell_targets[0][0])
        probe_path = first if first.is_absolute() else cwd / first

    repo_root = _find_repo_root(probe_path) or _find_repo_root(cwd)
    if repo_root is None:
        return None

    rel_checks: list[tuple[Path, bool]] = []
    py_contents: list[tuple[Path, str]] = []
    ts_contents: list[tuple[Path, str]] = []

    for raw_path, content in write_targets:
        rel = _to_repo_relative(raw_path, cwd, repo_root)
        if rel is not None:
            rel_checks.append((rel, False))
            if content is not None and rel.suffix == ".py":
                py_contents.append((rel, content))
            elif content is not None and rel.suffix in TYPESCRIPT_SUFFIXES:
                ts_contents.append((rel, content))

    for raw_path, is_dir in shell_targets:
        rel = _to_repo_relative(raw_path, cwd, repo_root)
        if rel is not None:
            rel_checks.append((rel, is_dir))

    err_msg = _validate_paths_with_shadow_ls_lint(repo_root, rel_checks)
    if err_msg is not None:
        return err_msg

    for rel, content in py_contents:
        err_msg = _validate_python_stdin_with_ruff(repo_root, rel, content)
        if err_msg is not None:
            return err_msg

    for rel, content in ts_contents:
        err_msg = _validate_typescript_stdin_with_prettier(repo_root, rel, content)
        if err_msg is not None:
            return err_msg
    return None


def _handle_post(payload: dict[str, Any], cwd: Path) -> str | None:
    tool_name = _resolve_tool_name(payload)
    tool_input = _resolve_tool_input(payload)
    if tool_name not in WRITE_TOOL_NAMES and tool_name not in SHELL_TOOL_NAMES:
        return None

    write_targets = _extract_write_targets(tool_input) if tool_name in WRITE_TOOL_NAMES else []
    probe_path = cwd
    if write_targets:
        first = Path(write_targets[0][0])
        probe_path = first if first.is_absolute() else cwd / first

    repo_root = _find_repo_root(probe_path) or _find_repo_root(cwd)
    if repo_root is None:
        return None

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


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Guardrail fail-closed MANTIS (PreToolUse/PostToolUse).")
    parser.add_argument("--phase", choices=("pre", "post"), default="pre")
    parser.add_argument("--format", choices=("stderr", "cursor", "codex", "copilot"), default="stderr")
    parser.add_argument("--cwd", default="")
    parser.add_argument("--self-test", action="store_true")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    if args.self_test:
        return self_test()

    raw_stdin = sys.stdin.read()
    if not raw_stdin.strip():
        payload: dict[str, Any] = {}
    else:
        try:
            loaded = json.loads(raw_stdin)
        except ValueError as exc:
            err_msg = _format_error(
                "payload JSON invalido recebido pelo hook.",
                str(exc),
                "verifique a integracao do hook no motor e envie JSON valido na entrada padrao.",
            )
            return _emit_decision(fmt=args.format, phase=args.phase, error_message=err_msg)
        if not isinstance(loaded, dict):
            err_msg = _format_error(
                "payload JSON do hook deve ser um objeto.",
                f"tipo recebido: {type(loaded).__name__}",
                "ajuste o wrapper do hook para serializar um objeto JSON.",
            )
            return _emit_decision(fmt=args.format, phase=args.phase, error_message=err_msg)
        payload = {str(k): v for k, v in loaded.items()}

    cwd_str = args.cwd or str(payload.get("cwd") or "") or os.getcwd()
    cwd = Path(cwd_str)

    err_msg = _handle_pre(payload, cwd) if args.phase == "pre" else _handle_post(payload, cwd)
    return _emit_decision(fmt=args.format, phase=args.phase, error_message=err_msg)


# BEGIN concise-test-summary -- copia versionada; a paridade entre todas as
# copias e conferida por tests/test_concise_test_summary.py. Nao edite um lado
# so. Sem anotacao de tipo e com os imports dentro das funcoes de proposito: o
# bloco cai em qualquer arquivo versionado (hook, gate, harness, suite) sem
# exigir `from __future__ import annotations` nem import novo no topo, porque os
# snapshots de runtime nao podem importar `tests/support.py`.
#
# Por que existe: o modo detalhado do unittest jogava no terminal uma linha por
# metodo de teste e o traceback inteiro de cada falha. Quem roda o validador
# oficial ou o reabencoamento quer o relatorio final, nao o trace. Aqui o
# detalhe vai para um buffer e o terminal recebe as contagens, uma linha curta
# por caso reprovado e `Próximo passo:`. Investigacao sob demanda:
# `OM_TEST_VERBOSE=1` ou `--verbose`, nunca por padrao.
CONCISE_VERBOSE_ENV = "OM_TEST_VERBOSE"
CONCISE_VERBOSE_FLAGS = ("--verbose", "-v")
CONCISE_EXCEPTION_LINE = r"^[A-Za-z_][A-Za-z0-9_.]*(?:Error|Exception|Exit|Failure|Interrupt)\b"
CONCISE_NO_DETAIL = "sem detalhe disponivel"


def concise_verbose(argv=None, environ=None):
    """Detalhe por teste e sempre opcional; nunca o padrao."""
    import os
    import sys

    args = list(sys.argv[1:] if argv is None else argv)
    env = os.environ if environ is None else environ
    return any(flag in args for flag in CONCISE_VERBOSE_FLAGS) or env.get(CONCISE_VERBOSE_ENV) == "1"


def concise_reason(trace, limit=240):
    """Uma linha com o motivo da falha, sem nenhum quadro de traceback."""
    import re

    lines = [line.rstrip() for line in (trace or "").strip().splitlines() if line.strip()]
    chosen = ""
    for line in lines:
        if re.match(CONCISE_EXCEPTION_LINE, line):
            chosen = line
    if not chosen:
        chosen = next((line.strip() for line in reversed(lines) if not line.startswith("  ")), "")
    return (chosen.strip() or CONCISE_NO_DETAIL)[:limit]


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
    verbose = concise_verbose(argv)
    buffer = io.StringIO()
    detail = sys.stderr if verbose else buffer
    result = unittest.TextTestRunner(stream=detail, verbosity=2 if verbose else 0).run(suite)
    counts = (
        f"{result.testsRun} teste(s), {len(result.failures)} falha(s), "
        f"{len(result.errors)} erro(s), {len(result.skipped)} ignorado(s)"
    )
    if result.wasSuccessful():
        print(f"{label}: PASS ({counts})")
        print(
            f"Próximo passo: nada a corrigir nesta etapa; para o detalhe por teste rode "
            f"{CONCISE_VERBOSE_ENV}=1 {rerun}."
        )
        return 0
    print(f"{label}: FAIL ({counts})", file=sys.stderr)
    for kind, entries in (("falha", result.failures), ("erro", result.errors)):
        for case, trace in entries:
            print(f"  - {kind}: {case.id()} -> {concise_reason(trace)}", file=sys.stderr)
    print(
        f"Próximo passo: corrija cada caso listado acima e reexecute {rerun}; para o traceback "
        f"completo de cada falha rode {CONCISE_VERBOSE_ENV}=1 {rerun}.",
        file=sys.stderr,
    )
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
