"""Script de verificacao local do padrao MANTIS."""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

COMMANDS: tuple[tuple[str, ...], ...] = (
    ("ls-lint",),
    ("ruff", "check"),
    ("basedpyright",),
    ("ast-grep", "scan"),
)


def main() -> int:
    root = Path(__file__).resolve().parents[2]
    for cmd in COMMANDS:
        proc = subprocess.run(cmd, cwd=root, check=False)
        if proc.returncode != 0:
            sys.stderr.write(
                f"FALHA em {' '.join(cmd)} (codigo {proc.returncode}).\n"
                f"Próximo passo: corrija os apontamentos e rode {' '.join(cmd)} novamente.\n"
            )
            return proc.returncode
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
