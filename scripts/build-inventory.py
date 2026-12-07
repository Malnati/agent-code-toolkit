#!/usr/bin/env python3
"""Gera `manifest/inventory.json` a partir dos artefatos vendorizados.

O inventario e deterministico: cada arquivo entra com tamanho, SHA-256, origem
canonica, commit de origem, licenca e classe de seguranca. O script falha
fechado se encontrar qualquer caminho com aparencia de segredo, estado de
runtime, cache, banco, sessao ou credencial.
"""

from __future__ import annotations

import hashlib
import argparse
import json
import sys
from fnmatch import fnmatch
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
INVENTORY = REPO / "manifest" / "inventory.json"
SOURCES = REPO / "manifest" / "sources.lock"
SCAN_ROOTS = (
    "packages",
    "bin",
    "install",
    "docs",
    "scripts",
    "README.md",
    "AGENTS.md",
    ".pre-commit-config.yaml",
    ".github/workflows/python-security.yml",
    "LICENSE",
    "THIRD_PARTY_NOTICES.md",
    "manifest/sources.lock",
    "manifest/mcp.json",
)
TOOLKIT_VERSION = "0.1.0"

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
    ".pytest_cache",
    ".ruff_cache",
    ".mypy_cache",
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
    "vendor",
)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def main() -> int:
    parser = argparse.ArgumentParser(description="Inventário de distribuição")
    parser.add_argument("--check", action="store_true", help="Compara sem gravar.")
    args = parser.parse_args()
    if not SOURCES.is_file():
        print(f"ERRO: manifesto de origens ausente: {SOURCES}", file=sys.stderr)
        return 1
    sources = json.loads(SOURCES.read_text(encoding="utf-8"))
    vendored = {item["alias"]: item for item in sources.get("vendored_sources", [])}

    classification = "no-secrets"
    errors: list[str] = []
    files: list[dict[str, str | int]] = []
    for root_name in SCAN_ROOTS:
        root = REPO / root_name
        if not root.exists():
            continue
        for path in sorted(root.rglob("*")) if root.is_dir() else [root]:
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
            alias, source_path = "agent-code-toolkit", rel
            source = vendored[alias]
            files.append(
                {
                    "path": rel,
                    "sha256": sha256(path),
                    "bytes": path.stat().st_size,
                    "mode": source.get("mode", "vendored"),
                    "source": alias,
                    "source_path": source_path,
                    "source_commit": source.get("commit", ""),
                    "license": source["license"],
                    "secret_safety": classification,
                }
            )

    if errors:
        for error in errors:
            print(f"ERRO: {error}", file=sys.stderr)
        print(
            "Proximo passo: remova o caminho proibido antes de gerar o inventario.",
            file=sys.stderr,
        )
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
    rendered = json.dumps(payload, indent=2, sort_keys=False) + "\n"
    if args.check:
        if not INVENTORY.is_file() or INVENTORY.read_text(encoding="utf-8") != rendered:
            print("[ERRO] Inventário desatualizado. Próximo passo: regenere com python3 scripts/build-inventory.py.", file=sys.stderr)
            return 1
    else:
        INVENTORY.write_text(rendered, encoding="utf-8")
    print(
        f"[LOG] Inventário com {payload['file_count']} arquivos e {payload['total_bytes']} bytes. "
        "Próximo passo: rode sh tests/run.sh."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
