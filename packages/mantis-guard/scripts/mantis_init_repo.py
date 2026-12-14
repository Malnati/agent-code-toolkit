#!/usr/bin/env python3
"""Inicializador idempotente de repositorios Python no padrao MANTIS + Vertical Slices.

Copia os arquivos do template `templates/mantis-python/` para um repositorio alvo
sem sobrescrever arquivos ja existentes (a menos que `--force` seja passado).
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
TEMPLATES_ROOT = REPO_ROOT / "templates"
TEMPLATE_DIRS = {name: f"mantis-{name}" for name in ("python", "typescript", "docs", "react", "django", "mixed", "automation", "runbooks")}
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
        default="python",
        help="Template MANTIS a aplicar (default: python).",
    )
    parser.add_argument("--dry-run", action="store_true", help="Apenas lista o que seria criado.")
    parser.add_argument("--force", action="store_true", help="Sobrescreve arquivos ja existentes.")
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
    block = newline.join(line.encode() for line in (BEGIN, source, END))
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


def detect_template(target: Path) -> str:
    """Classify source files without following symlinks or inspecting generated output."""
    paths = []
    generated = {"node_modules", "dist", "build", "coverage", "__pycache__", "vendor"}
    for directory, children, files in os.walk(target, onerror=raise_walk_error):
        children[:] = [name for name in children if not name.startswith(".") and name not in generated]
        relative = Path(directory).relative_to(target)
        paths.extend(relative / name for name in files if not name.startswith("."))
    suffixes = {path.suffix for path in paths}
    names = {path.name for path in paths}
    if "manage.py" in names and any("migrations" in path.parts for path in paths):
        return "django"
    if "package.json" in names and ".tsx" in suffixes:
        return "react"
    if ".py" in suffixes and suffixes.intersection({".js", ".mjs", ".ts", ".tsx"}):
        return "mixed"
    if ".py" in suffixes and suffixes.intersection({".sh", ".bash"}):
        return "automation"
    if ".py" in suffixes:
        return "python"
    if suffixes.intersection({".ts", ".tsx"}):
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
    try:
        selected = detect_template(target) if args.template == "auto" else args.template
    except ValueError:
        print("[ERRO] Perfil indeterminado. Próximo passo: selecione --template explicitamente.", file=sys.stderr)
        return 1
    template_root = TEMPLATES_ROOT / TEMPLATE_DIRS[selected]
    if not template_root.is_dir():
        print("[ERRO] Template ausente. Próximo passo: restaure o pacote MANTIS no prefixo usado.", file=sys.stderr)
        return 1

    try:
        original, guidance = _guidance(target, template_root, args.profile == "strict-mantis")
    except ValueError:
        print("[ERRO] AGENTS.md não foi atualizado. Próximo passo: resolva marcadores MANTIS "
              "conflitantes ou use um arquivo regular.", file=sys.stderr)
        return 1
    agents = target / "AGENTS.md"
    exists = agents.exists()
    created = int(not exists)
    updated = int(exists and original != guidance)
    preserved = int(exists and original == guidance)
    if not args.dry_run and original != guidance:
        agents.write_bytes(guidance)


    for src in _iter_template_files(args.profile, template_root):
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
    next_step = ("revise e repita sem --dry-run se quiser aplicar" if args.dry_run
                 else "valide o checkout com code-check")
    print(f"[LOG] {mode} [{selected}] ({created} novos, {updated} atualizados, {preserved} preservados). "
          f"Próximo passo: {next_step}.")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, UnicodeError):
        print("[ERRO] Configuração MANTIS não concluída. Próximo passo: confira os templates e as permissões do checkout.", file=sys.stderr)
        raise SystemExit(1) from None
