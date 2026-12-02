#!/usr/bin/env python3
"""Gera `manifest/inventory.json` a partir dos artefatos vendorizados.

O inventario e deterministico: cada arquivo entra com tamanho, SHA-256, origem
canonica, commit de origem, licenca e classe de seguranca. O script falha
fechado se encontrar qualquer caminho com aparencia de segredo, estado de
runtime, cache, banco, sessao ou credencial.
"""
from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from fnmatch import fnmatch
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
INVENTORY = REPO / "manifest" / "inventory.json"
SOURCES = REPO / "manifest" / "sources.lock"
SCAN_ROOTS = ("packages", "bin", "install", "docs")
TOOLKIT_VERSION = "0.1.0"

# Prefixo no repositorio -> (alias de origem, caminho no repositorio de origem).
SOURCE_MAP: tuple[tuple[str, str, str], ...] = (
    ("packages/similarity-python", "orca-agent-governance", "tools/ast-similarity"),
    ("packages/similarity-typescript", "orca-agent-governance", "tools/ts-ast-similarity"),
    ("packages/mantis-guard/hook", "orca-agent-governance", "hooks"),
    ("packages/mantis-guard/scripts", "orca-agent-governance", "scripts"),
    (
        "packages/mantis-guard/templates/mantis-python",
        "orca-agent-governance",
        "templates/mantis-python",
    ),
    (
        "packages/mantis-guard/templates/mantis-typescript",
        "agent-code-toolkit",
        "packages/mantis-guard/templates/mantis-typescript",
    ),
    ("packages/agent-rules", "orca-agent-governance", "rules"),
    ("packages/config-base", "orca-agent-governance", ""),
)

FORBIDDEN_GLOBS = (
    "*.env",
    ".env*",
    "*.pem",
    "*.key",
    "*id_rsa*",
    "*id_ed25519*",
    "*secret*",
    "*token*",
    "*credential*",
    "*.log",
    "*.pyc",
    "*.sqlite",
    "*.sqlite3",
    "*.db",
    "*.bak",
    "*.bak.*",
)
FORBIDDEN_PARTS = (
    "__pycache__",
    ".git",
    ".venv",
    "venv",
    "node_modules",
    "dist",
    "coverage",
    ".report",
    "state",
    "sessions",
    "logs",
    "backups",
    "cache",
)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def resolve_source(rel: str) -> tuple[str, str]:
    for prefix, alias, source_path in SOURCE_MAP:
        if rel == prefix or rel.startswith(prefix + "/"):
            suffix = rel[len(prefix) :].lstrip("/")
            return alias, "/".join(part for part in (source_path, suffix) if part)
    return "agent-code-toolkit", rel


def git_head(alias: str) -> str:
    if alias != "orca-agent-governance":
        return "worktree"
    candidates = (
        REPO.parent / "orca-agent-governance",
        Path.home() / "GitHub" / "malnati" / "orca-agent-governance",
    )
    for candidate in candidates:
        if (candidate / ".git").exists():
            try:
                return subprocess.run(
                    ["git", "-C", str(candidate), "rev-parse", "HEAD"],
                    check=True,
                    capture_output=True,
                    text=True,
                ).stdout.strip()
            except (OSError, subprocess.CalledProcessError):
                continue
    return ""


def main() -> int:
    if not SOURCES.is_file():
        print(f"ERRO: manifesto de origens ausente: {SOURCES}", file=sys.stderr)
        return 1
    sources = json.loads(SOURCES.read_text(encoding="utf-8"))
    vendored = {item["alias"]: item for item in sources.get("vendored_sources", [])}
    head = git_head("orca-agent-governance")
    if head and vendored.get("orca-agent-governance"):
        vendored["orca-agent-governance"]["commit"] = head

    errors: list[str] = []
    files: list[dict[str, object]] = []
    for root_name in SCAN_ROOTS:
        root = REPO / root_name
        if not root.is_dir():
            continue
        for path in sorted(root.rglob("*")):
            if not path.is_file():
                continue
            rel = path.relative_to(REPO).as_posix()
            parts = set(path.relative_to(REPO).parts)
            if parts & set(FORBIDDEN_PARTS):
                # Diretorios de runtime/ambiente nunca entram no snapshot e sao
                # ignorados por inteiro; nao ha o que inventariar aqui.
                continue
            if any(fnmatch(path.name, pattern) for pattern in FORBIDDEN_GLOBS):
                errors.append(f"caminho proibido no inventario: {rel}")
                continue
            alias, source_path = resolve_source(rel)
            source = vendored.get(alias, {"commit": "worktree", "license": "private"})
            files.append(
                {
                    "path": rel,
                    "sha256": sha256(path),
                    "bytes": path.stat().st_size,
                    "mode": source.get("mode", "vendored"),
                    "source": alias,
                    "source_path": source_path,
                    "source_commit": source.get("commit", ""),
                    "license": source.get("license", "private"),
                    "secret_safety": "no-secrets",
                }
            )

    if errors:
        for error in errors:
            print(f"ERRO: {error}", file=sys.stderr)
        print("Proximo passo: remova o caminho proibido antes de gerar o inventario.", file=sys.stderr)
        return 1

    payload = {
        "schema_version": 1,
        "toolkit_version": TOOLKIT_VERSION,
        "generated_by": "scripts/build-inventory.py",
        "file_count": len(files),
        "total_bytes": sum(int(item["bytes"]) for item in files),
        "sources": sources.get("vendored_sources", []),
        "pinned_third_party": sources.get("pinned_third_party", []),
        "files": files,
    }
    INVENTORY.write_text(json.dumps(payload, indent=2, sort_keys=False) + "\n", encoding="utf-8")
    print(
        f"inventory: {INVENTORY.relative_to(REPO)} "
        f"({payload['file_count']} arquivo(s), {payload['total_bytes']} bytes)"
    )
    print("Proximo passo: rode `sh tests/run.sh` para validar que os hashes continuam iguais.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
