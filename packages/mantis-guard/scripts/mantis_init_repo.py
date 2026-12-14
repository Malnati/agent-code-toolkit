#!/usr/bin/env python3
"""Inicializador idempotente de repositorios no padrao MANTIS + Vertical Slices.

Copia o template escolhido e preserva hooks locais mesmo com --force.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import subprocess
from pathlib import Path

from ci_profiles import single_spa
from project_ci import configure, github_root, sources

REPO_ROOT = Path(__file__).resolve().parents[1]
TEMPLATES_ROOT = REPO_ROOT / "templates"
TEMPLATE_DIRS = {name: f"mantis-{name}" for name in ("python", "typescript", "docs", "react", "sspa", "django", "mixed", "automation", "runbooks")}
PRE_PUSH = Path(".githooks/pre-push")
GITHUB_WORKFLOW = Path(".github/workflows/mantis.yml")
GUIDANCE = REPO_ROOT.parent / "agent-rules/mantis-codex.section.md"
BEGIN = "<!-- BEGIN MANTIS-CODEX -->"
END = "<!-- END MANTIS-CODEX -->"

ADAPT_EXISTING_FILES = (
    ".ls-lint.yml",
    "sgconfig.yml",
    ".rules/ast-grep-rules.yml",
    ".serena/project.yml",
)


class ReportParser(argparse.ArgumentParser):
    def error(self, message):
        self.exit(2, "[ERRO] Argumentos de mantis-init inválidos. Próximo passo: consulte mantis-init --help.\n")


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = ReportParser(
        description="Inicializa as configuracoes MANTIS de um repositorio.",
    )
    parser.add_argument("target", help="Diretorio raiz do repositorio alvo.")
    parser.add_argument(
        "--profile",
        choices=("strict-mantis", "adapt-existing"),
        default="strict-mantis",
        help="strict-mantis: scaffold completo; adapt-existing: apenas arquivos de governanca base.",
    )
    parser.add_argument(
        "--template",
        choices=("auto", *TEMPLATE_DIRS),
        help="Template MANTIS a aplicar (auto em checkouts GitHub; python em outros destinos).",
    )
    parser.add_argument("--github-actions", action="store_true",
                        help="Inclui o workflow adicional de pre-push para Python ou TypeScript.")
    parser.add_argument("--dry-run", action="store_true", help="Apenas lista o que seria criado.")
    parser.add_argument("--force", action="store_true",
                        help="Sobrescreve arquivos do template, exceto hooks e workflows existentes.")
    return parser.parse_args(argv)


IGNORED_TEMPLATE_PARTS = frozenset({
    "__pycache__",
    ".ruff_cache",
    ".pytest_cache",
    ".mypy_cache",
    ".DS_Store",
})


def _iter_template_files(profile: str, template_root: Path) -> list[Path]:
    if profile == "adapt-existing":
        return [template_root / rel for rel in ADAPT_EXISTING_FILES if (template_root / rel).is_file()]
    return sorted(
        p
        for p in template_root.rglob("*")
        if p.is_file() and not any(part in IGNORED_TEMPLATE_PARTS for part in p.relative_to(template_root).parts)
    )


def _guidance(target: Path, template_root: Path, scaffold: bool) -> tuple[bytes, bytes]:
    dest = target / "AGENTS.md"
    if dest.is_symlink() or (dest.exists() and not dest.is_file()):
        raise ValueError("AGENTS.md")
    original = dest.read_bytes() if dest.is_file() else b""
    base = original
    if not dest.is_file() and scaffold:
        base = (template_root / "AGENTS.md").read_bytes()
    source = GUIDANCE.read_text(encoding="utf-8").strip()
    newline = b"\r\n" if b"\r\n" in base else b"\n"
    block = newline.join(line.encode() for line in (BEGIN, "", source, "", END))
    start, end = BEGIN.encode(), END.encode()
    if start not in base and end not in base:
        separator = b"" if not base else newline if base.endswith(b"\n") else newline * 2
        return original, base + separator + block + newline
    if base.count(start) != 1 or base.count(end) != 1:
        raise ValueError("AGENTS.md")
    lines = base.splitlines(keepends=True)
    first = next((i for i, line in enumerate(lines) if line.rstrip(b"\r\n") == start), -1)
    last = next((i for i, line in enumerate(lines) if line.rstrip(b"\r\n") == end), -1)
    if first < 0 or last <= first:
        raise ValueError("AGENTS.md")
    trailing = lines[last][len(end):]
    return original, b"".join(lines[:first]) + block + trailing + b"".join(lines[last + 1:])


def raise_walk_error(error: OSError) -> None:
    raise error


def local_paths(target: Path) -> list[Path]:
    """Discover files in a standalone scaffold target."""
    paths = []
    generated = {"node_modules", "dist", "build", "coverage", "__pycache__", "vendor"}
    for directory, children, files in os.walk(target, onerror=raise_walk_error):
        children[:] = [name for name in children if not name.startswith(".") and name not in generated]
        relative = Path(directory).relative_to(target)
        paths.extend(relative / name for name in files if not name.startswith("."))
    return paths


def detect_template(target: Path, paths) -> str:
    suffixes = {path.suffix for path in paths}
    names = {path.name for path in paths}
    if "manage.py" in names and ("settings.py" in names or any("migrations" in path.parts for path in paths)):
        return "django"
    for manifest in (target / path for path in paths if path.name == "package.json"):
        if manifest.is_symlink():
            continue
        try:
            package = json.loads(manifest.read_text())
        except (UnicodeError, ValueError):
            continue
        if isinstance(package, dict) and single_spa(package):
            return "sspa"
    if "package.json" in names and ".tsx" in suffixes:
        return "react"
    if ".py" in suffixes and suffixes.intersection({".js", ".mjs", ".ts", ".tsx"}):
        return "mixed"
    if ".py" in suffixes and suffixes.intersection({".sh", ".bash"}):
        return "automation"
    if suffixes & {".py", ".pyi"}:
        return "python"
    if "tsconfig.json" in names or suffixes.intersection({".ts", ".tsx", ".mts", ".cts"}):
        return "typescript"
    if any(path.match("docs/runbooks/RB-*/*") for path in paths):
        return "runbooks"
    if ".md" in suffixes and suffixes <= {".md", ".html", ".svg", ".jpg", ".mmd", ".yml", ".yaml", ""}:
        return "docs"
    raise ValueError("template")


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    target = Path(args.target).expanduser()
    if not target.is_dir():
        print("[ERRO] Diretório alvo ausente. Próximo passo: informe um diretório existente ou crie o checkout.", file=sys.stderr)
        return 1
    github = github_root(target.resolve())
    files = sources(github) if github else None
    if github:
        target = github
    try:
        selected = args.template or ("auto" if github else "python")
        if selected == "auto":
            selected = detect_template(target, files if files is not None else local_paths(target))
    except ValueError:
        if github and args.profile == "adapt-existing":
            print("[INFORMAÇÃO] Nenhuma verificação aplicável. Próximo passo: revise o perfil quando o projeto mudar.")
            return 0
        print("[ERRO] Perfil indeterminado. Próximo passo: selecione --template explicitamente.", file=sys.stderr)
        return 1
    template_root = TEMPLATES_ROOT / TEMPLATE_DIRS[selected]
    if not template_root.is_dir():
        print("[ERRO] Template ausente. Próximo passo: restaure o pacote MANTIS no prefixo usado.", file=sys.stderr)
        return 1

    shared = [PRE_PUSH] if selected in {"python", "typescript"} else []
    if args.github_actions:
        if not shared:
            raise ValueError("--github-actions requer o template python ou typescript")
        shared.append(GITHUB_WORKFLOW)
    for rel in shared:
        # Check each parent before descending into an existing checkout.
        parent = target
        for part in rel.parts[:-1]:
            parent /= part
            if parent.is_symlink() or (parent.exists() and not parent.is_dir()):
                print(f"[ERRO] Diretório inválido. Próximo passo: confira os diretórios de {rel} "
                      "e remova links simbólicos desse caminho.", file=sys.stderr)
                return 1
        dest = target / rel
        if dest.is_symlink() or (dest.exists() and not dest.is_file()):
            print(f"[ERRO] Destino inválido. Próximo passo: use um arquivo regular em {rel}.", file=sys.stderr)
            return 1

    try:
        original, guidance = _guidance(target, template_root, args.profile == "strict-mantis")
    except ValueError:
        print("[ERRO] AGENTS.md não foi atualizado. Próximo passo: resolva marcadores MANTIS "
              "conflitantes ou use um arquivo regular.", file=sys.stderr)
        return 1
    scaffold = _iter_template_files(args.profile, template_root)
    package = target / "package.json"
    if (template_root / "package-lock.json" in scaffold and package.exists() and not args.force
            and (package.is_symlink() or package.read_bytes() != (template_root / "package.json").read_bytes())):
        scaffold.remove(template_root / "package-lock.json")
    if github:
        for src in scaffold:
            dest = target / src.relative_to(template_root)
            if dest.resolve() != dest:
                raise ValueError(f"destino de template com link simbólico: {dest.name!r}")
        configure(github, files, template_root, selected, scaffold, args.dry_run)
    agents = target / "AGENTS.md"
    exists = agents.exists()
    created = int(not exists)
    updated = int(exists and original != guidance)
    preserved = int(exists and original == guidance)
    for rel in shared:
        dest = target / rel
        if dest.exists():
            preserved += 1
            continue
        payload = (TEMPLATES_ROOT / "common" / rel).read_bytes()
        if not args.dry_run:
            dest.parent.mkdir(parents=True, exist_ok=True)
            with dest.open("xb") as stream:
                stream.write(payload)
            if rel == PRE_PUSH:
                dest.chmod(0o755)
        created += 1

    if not args.dry_run and original != guidance:
        agents.write_bytes(guidance)

    for src in scaffold:
        rel = src.relative_to(template_root)
        if rel == Path("AGENTS.md"):
            continue
        dest = target / rel
        if dest.exists() and not args.force:
            preserved += 1
            continue
        action = "ATUALIZADO" if dest.exists() else "CRIADO"
        if not args.dry_run:
            dest.parent.mkdir(parents=True, exist_ok=True)
            content = src.read_text(encoding="utf-8")
            if rel == Path(".serena/project.yml"):
                content = content.replace("mantis-python-template", target.resolve().name)
            dest.write_text(content, encoding="utf-8")
        if action == "CRIADO":
            created += 1
        else:
            updated += 1

    mode = "Simulação sem escrita" if args.dry_run else "Configuração MANTIS concluída"
    next_step = "valide o checkout com code-check"
    if args.dry_run:
        next_step = "revise e repita sem --dry-run se quiser aplicar"
    elif shared:
        next_step = "revise .githooks/pre-push e valide o checkout com code-check"
    print(f"[LOG] {mode} [{selected}] ({created} novos, {updated} atualizados, {preserved} preservados). "
          f"Próximo passo: {next_step}.")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except ValueError as exc:
        print(f"[ERRO] Configuração inválida ({exc}). Próximo passo: revise o checkout.", file=sys.stderr)
        raise SystemExit(1) from None
    except (OSError, subprocess.SubprocessError):
        print("[ERRO] Configuração MANTIS não concluída. Próximo passo: confira os templates e as permissões do checkout.", file=sys.stderr)
        raise SystemExit(1) from None
