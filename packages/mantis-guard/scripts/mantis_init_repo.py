#!/usr/bin/env python3
"""Inicializador idempotente de repositorios Python no padrao MANTIS + Vertical Slices.

Copia os arquivos do template `templates/mantis-python/` para um repositorio alvo
sem sobrescrever arquivos ja existentes (a menos que `--force` seja passado).
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
TEMPLATES_ROOT = REPO_ROOT / "templates"
TEMPLATE_DIRS = {"python": "mantis-python", "typescript": "mantis-typescript"}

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
        description="Inicializa configuracoes MANTIS + Vertical Slices em um repositorio Python.",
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
        choices=tuple(TEMPLATE_DIRS),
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


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    template_root = TEMPLATES_ROOT / TEMPLATE_DIRS[args.template]
    target = Path(args.target).expanduser()
    if not target.is_dir():
        print("[ERRO] Diretório alvo ausente. Próximo passo: informe um diretório existente ou crie o checkout.", file=sys.stderr)
        return 1
    if not template_root.is_dir():
        print("[ERRO] Template ausente. Próximo passo: restaure o pacote MANTIS no prefixo usado.", file=sys.stderr)
        return 1

    created = 0
    preserved = 0
    updated = 0

    for src in _iter_template_files(args.profile, template_root):
        rel = src.relative_to(template_root)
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
            if rel == Path("AGENTS.md"):
                content = content.replace("MANTIS Python", f"MANTIS {args.template.title()}")
            dest.write_text(content, encoding="utf-8")
        if action == "CRIADO":
            created += 1
        else:
            updated += 1

    mode = "Simulação sem escrita" if args.dry_run else "Configuração MANTIS concluída"
    next_step = ("revise e repita sem --dry-run se quiser aplicar" if args.dry_run
                 else "valide o checkout com code-check")
    print(f"[LOG] {mode} ({created} novos, {updated} atualizados, {preserved} preservados). "
          f"Próximo passo: {next_step}.")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, UnicodeError):
        print("[ERRO] Configuração MANTIS não concluída. Próximo passo: confira os templates e as permissões do checkout.", file=sys.stderr)
        raise SystemExit(1) from None
