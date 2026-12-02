#!/usr/bin/env python3
"""Verifica a instalacao e detecta drift entre o snapshot e as origens.

Saida:
  - falha (exit 1) quando um arquivo instalado esta ausente ou com SHA-256
    diferente do inventario;
  - aviso (exit 0) quando a origem canonica mudou depois do commit vendorizado,
    quando um arquivo de configuracao gerenciado sumiu, ou quando uma ferramenta
    externa esperada nao esta no PATH. Drift nunca bloqueia.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sys
from pathlib import Path

CANONICAL_REPOS = (
    Path.home() / "GitHub" / "malnati" / "orca-agent-governance",
    Path.home() / "GitHub" / "malnati" / "agent-code-toolkit",
)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def installed_path(rel: str, prefix: Path) -> Path | None:
    if rel.startswith("packages/"):
        return prefix / "lib" / "agent-code-toolkit" / rel[len("packages/") :]
    if rel.startswith("bin/"):
        return prefix / "bin" / rel[len("bin/") :]
    if rel.startswith(("install/", "scripts/")):
        return prefix / "share" / "agent-code-toolkit" / rel
    return None


def canonical_path(rel: str, source: str, source_path: str) -> Path | None:
    if source == "agent-code-toolkit":
        for repo in CANONICAL_REPOS:
            if repo.name == "agent-code-toolkit" and (repo / rel).is_file():
                return repo / rel
        return None
    for repo in CANONICAL_REPOS:
        if repo.name != "orca-agent-governance":
            continue
        candidate = repo / source_path
        if candidate.is_file():
            return candidate
    return None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Verifica instalacao do agent-code-toolkit.")
    parser.add_argument("--prefix", default=str(Path.home() / ".local"))
    parser.add_argument("--manifest", default="")
    parser.add_argument("--installed-only", action="store_true")
    args = parser.parse_args(argv)

    repo = Path(__file__).resolve().parents[1]
    manifest_path = Path(args.manifest) if args.manifest else repo / "manifest" / "inventory.json"
    if not manifest_path.is_file():
        print(f"ERRO: inventario ausente: {manifest_path}", file=sys.stderr)
        print("Proximo passo: rode `python3 scripts/build-inventory.py`.", file=sys.stderr)
        return 1

    inventory = json.loads(manifest_path.read_text(encoding="utf-8"))
    prefix = Path(args.prefix).expanduser().resolve()
    missing: list[str] = []
    mismatched: list[str] = []
    drift: list[str] = []
    checked = 0

    for item in inventory.get("files", []):
        rel = item["path"]
        installed = installed_path(rel, prefix)
        if installed is None:
            continue
        if not args.installed_only:
            checked += 1
            if not installed.is_file():
                missing.append(str(installed))
                continue
            if sha256(installed) != item["sha256"]:
                mismatched.append(str(installed))
        source = canonical_path(rel, str(item.get("source", "")), str(item.get("source_path", "")))
        if source is not None and sha256(source) != item["sha256"]:
            drift.append(f"{rel} (origem: {source})")

    if missing:
        print(f"FALHA: {len(missing)} arquivo(s) instalado(s) ausente(s):")
        for path in missing[:20]:
            print(f"  - {path}")
    if mismatched:
        print(f"FALHA: {len(mismatched)} arquivo(s) com SHA-256 divergente:")
        for path in mismatched[:20]:
            print(f"  - {path}")
    if drift:
        print(f"AVISO: {len(drift)} arquivo(s) com drift em relacao a origem canonica:")
        for entry in drift[:20]:
            print(f"  - {entry}")
        print("  Drift e apenas aviso: o snapshot continua valido e reproduzivel.")

    state_path = prefix / "share" / "agent-code-toolkit" / "state" / "managed.json"
    if state_path.is_file():
        state = json.loads(state_path.read_text(encoding="utf-8"))
        for engine, modes in state.items():
            for mode, files in modes.items():
                for file in files:
                    if not Path(file).exists():
                        print(f"AVISO: configuracao gerenciada ausente: {engine}/{mode} -> {file}")

    for tool in ("ls-lint", "ast-grep", "python3", "node", "npm", "uv"):
        if shutil.which(tool) is None:
            print(f"AVISO: ferramenta externa ausente no PATH: {tool}")

    if missing or mismatched:
        print(f"verify: FAIL ({len(missing)} ausente(s), {len(mismatched)} divergente(s))")
        print("Proximo passo: reexecute `install/install.sh install` para reparar os arquivos.")
        return 1
    print(f"verify: PASS ({checked} arquivo(s) instalado(s) conferido(s))")
    if drift:
        print("Proximo passo: se o drift for intencional, atualize manifest/sources.lock e o inventario.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
