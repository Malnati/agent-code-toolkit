#!/bin/sh
# Bateria de testes do agent-code-toolkit. Sem rede por padrao.
set -eu

SCRIPT_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
REPO_ROOT=$(CDPATH= cd -- "$SCRIPT_DIR/.." && pwd)

echo "== sintaxe shell =="
find "$REPO_ROOT" -path '*/.git' -prune -o -path '*/node_modules' -prune -o -name '*.sh' -type f -print |
while IFS= read -r file; do
    sh -n "$file" || {
        echo "FALHA: sh -n $file"
        exit 1
    }
done

echo "== sintaxe e self-test Python =="
python3 - "$REPO_ROOT" <<'PY'
import sys
from pathlib import Path

root = Path(sys.argv[1])
for path in sorted(root.rglob("*.py")):
    if any(part in {".git", "node_modules", ".venv", "dist", "coverage"} for part in path.parts):
        continue
    compile(path.read_text(encoding="utf-8"), str(path), "exec")
print("OK    python compila")
PY
python3 -B "$REPO_ROOT/packages/mantis-guard/hook/mantis_repo_guard.py" --self-test

echo "== testes unitarios =="
python3 -B "$SCRIPT_DIR/run_tests.py"
python3 -B -m unittest discover -s "$SCRIPT_DIR" -p "test_deploy_sec*.py"

echo "Proximo passo: nada a corrigir; a bateria passou."
