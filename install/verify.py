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
    if rel.startswith(("install/", "scripts/")) or rel in ("manifest/mcp.json", "manifest/sources.lock"):
        return prefix / "share" / "agent-code-toolkit" / rel
    return None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Verifica instalacao do agent-code-toolkit."
    )
    parser.add_argument("--prefix", default=str(Path.home() / ".local"))
    parser.add_argument("--manifest", default="")
    parser.add_argument("--installed-only", action="store_true")
    parser.add_argument(
        "--source-repo", type=Path, help="Checkout explicito para avisos de drift"
    )
    args = parser.parse_args(argv)

    repo = Path(__file__).resolve().parents[1]
    manifest_path = (
        Path(args.manifest) if args.manifest else repo / "manifest" / "inventory.json"
    )
    if not manifest_path.is_file():
        print(f"ERRO: inventario ausente: {manifest_path}", file=sys.stderr)
        print(
            "Proximo passo: rode `python3 scripts/build-inventory.py`.", file=sys.stderr
        )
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
        checked += 1
        if not installed.is_file():
            missing.append(str(installed))
            continue
        if sha256(installed) != item["sha256"]:
            mismatched.append(str(installed))
        if args.source_repo and not args.installed_only:
            source = args.source_repo / rel
            if source.is_file() and sha256(source) != item["sha256"]:
                drift.append(rel)

    state_path = prefix / "share" / "agent-code-toolkit" / "state" / "managed.json"
    missing_config = 0
    if state_path.is_file():
        state = json.loads(state_path.read_text(encoding="utf-8"))
        for modes in state.values():
            for files in modes.values():
                missing_config += sum(not Path(file).exists() for file in files)

    absent_tools = [tool for tool in ("ls-lint", "ast-grep", "python3", "node", "npm", "uv")
                    if shutil.which(tool) is None]
    if missing or mismatched:
        print(f"[ERRO] verify: FAIL ({len(missing)} ausentes, {len(mismatched)} divergentes). "
              "Próximo passo: revise o prefixo e reaplique o instalador aprovado com --yes.",
              file=sys.stderr)
        return 1
    if drift or missing_config or absent_tools:
        print(f"[AVISO] verify: PASS ({checked} arquivos, {len(drift)} diferenças na origem, "
              f"{missing_config} configurações ausentes, dependências ausentes: "
              f"{', '.join(absent_tools) or 'nenhuma'}). Próximo passo: confira a origem, "
              "reponha as dependências indicadas e execute mcp doctor para conferir o registro.")
        return 0
    print(f"[LOG] verify: PASS ({checked} arquivos conferidos). Próximo passo: nenhuma ação adicional.")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, ValueError, TypeError, AttributeError, KeyError):
        print("[ERRO] Inventário ou estado inválido. Próximo passo: confira a origem do manifesto e as permissões do prefixo.",
              file=sys.stderr)
        raise SystemExit(2) from None
