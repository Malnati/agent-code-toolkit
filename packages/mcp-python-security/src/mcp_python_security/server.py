"""Typed stdio tools for offline Python security review."""

import argparse
import json
import os
import re
import tempfile
from pathlib import Path
from typing import Any

from mcp.server.fastmcp import FastMCP

from .findings import LEVELS, canonical, explain, report
from .scanners import analyze_dependencies, analyze_python, run_json
from .workspace import MAX_FILE, ScanError, resolve, stage

mcp = FastMCP("mcp-python-security", log_level="ERROR")
SNIPPET_NAME = re.compile(r"[a-zA-Z0-9_][a-zA-Z0-9_.-]{0,100}\.pyi?")


def scan(*, path=".", project=False, threshold=None, snippet=None):
    findings = []
    try:
        threshold = (threshold or os.environ.get("SEVERITY_THRESHOLD", "MEDIUM")).strip().upper()
        if threshold not in LEVELS:
            raise ScanError("Severidade inválida. Use LOW, MEDIUM, HIGH ou CRITICAL.")
        with tempfile.TemporaryDirectory(prefix="python-security-") as temporary:
            scratch = Path(temporary)
            snapshot = scratch / "source"
            snapshot.mkdir()
            if snippet is not None:
                code = snippet.encode("utf-8")
                if not SNIPPET_NAME.fullmatch(path) or len(code) > MAX_FILE:
                    raise ScanError("Nome ou tamanho de snippet inválido.")
                (snapshot / path).write_bytes(code)
            else:
                configured_root = os.environ.get("ALLOWED_WORKSPACE_DIR")
                if not configured_root:
                    raise ScanError("Configure ALLOWED_WORKSPACE_DIR.")
                root = Path(configured_root).resolve(strict=True)
                if not root.is_dir():
                    raise ScanError("ALLOWED_WORKSPACE_DIR precisa ser um diretório.")
                target = resolve(root, path)
                if project and not target.is_dir():
                    raise ScanError("O alvo precisa ser um diretório.")
                if not project and (not target.is_file() or target.suffix not in {".py", ".pyi"}):
                    raise ScanError("O alvo precisa ser um arquivo Python.")
                stage(root, target, snapshot)
            findings.extend(analyze_python(snapshot, scratch))
            if project:
                value = os.environ.get("OFFLINE_CACHE_DIR")
                cache = Path(value).resolve() if value else None
                findings.extend(analyze_dependencies(snapshot, scratch, cache))
    except ScanError as exc:
        return report(findings, threshold if threshold in LEVELS else "MEDIUM", error=str(exc))
    except (OSError, ValueError, KeyError, TypeError, RuntimeError, RecursionError):
        return report(findings, threshold if threshold in LEVELS else "MEDIUM",
                      error="Análise incompleta. Verifique os arquivos e a configuração local.")
    return report(findings, threshold)


@mcp.tool(structured_output=True)
def scan_python_snippet(code: str, filename_hint: str = "snippet.py") -> dict[str, Any]:
    """Analisa código Python recebido em memória, sem escrever no workspace."""
    return scan(path=filename_hint, snippet=code)


@mcp.tool(structured_output=True)
def scan_python_file(file_path: str) -> dict[str, Any]:
    """Analisa um arquivo Python dentro do workspace autorizado."""
    return scan(path=file_path)


@mcp.tool(structured_output=True)
def scan_python_project(target_path: str = ".", severity_threshold: str = "MEDIUM") -> dict[str, Any]:
    """Analisa código Python e dependências com a base local de vulnerabilidades."""
    # The deployment default applies when given the MCP schema's default threshold.
    return scan(path=target_path, project=True,
                threshold=os.environ.get("SEVERITY_THRESHOLD", "MEDIUM")
                if severity_threshold == "MEDIUM" else severity_threshold)


@mcp.tool(structured_output=True)
def explain_and_remediate_rule(rule_id: str) -> dict[str, Any]:
    """Consulta a descrição, CWE e remediação de uma regra no catálogo local."""
    result = explain(rule_id)
    rule = canonical(rule_id.strip().upper())
    if result["status"] == "PASS" or not re.fullmatch(r"(S|ASYNC|PTH|TID)\d{3}", rule):
        return result
    try:
        with tempfile.TemporaryDirectory(prefix="python-security-rule-") as temporary:
            details = run_json("ruff", ["rule", rule, "--output-format", "json"], Path(temporary))
    except ScanError:
        return result
    description = details["explanation"].partition("## Why is this bad?")[2].split("##", 1)[0]
    return {"status": "PASS", "rule": rule, "cwe": None, "severity": "MEDIUM",
            "message": details["summary"][:300],
            "suggestion": " ".join(description.split())[:500] or details["summary"][:300]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", metavar="DIR", help="Rodar o mesmo scanner sem MCP.")
    parser.add_argument("--severity", choices=LEVELS, help="Severidade mínima para bloquear.")
    args = parser.parse_args()
    if args.check is None:
        mcp.run(transport="stdio")
        return
    result = scan(path=args.check, project=True, threshold=args.severity)
    print(json.dumps(result, ensure_ascii=False, separators=(",", ":")))
    raise SystemExit(0 if result["status"] == "PASS" else 1)


if __name__ == "__main__":
    main()
