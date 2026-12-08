#!/bin/sh
# Verificacao local do repositorio e de uma instalacao existente.
#
# Uso: install/verify.sh [--repo DIR] [--prefix DIR]
set -eu

if [ "${1-}" != "--toolkit-internal" ]; then
    case "${1-}" in
        -h | --help)
            printf '%s\n' '[LOG] Uso: sh install/verify.sh [--repo DIR] [--prefix DIR]. Próximo passo: informe o checkout ou prefixo a verificar.'
            exit 0 ;;
    esac
    if sh "$0" --toolkit-internal "$@" >/dev/null 2>&1; then
        printf '%s\n' '[LOG] Inventário e verificações locais conferidos. Próximo passo: rode mcp doctor para conferir os registros do agente.'
        exit 0
    else
        status=$?
        printf '[ERRO] Verificação local falhou (código %s). Próximo passo: execute python3 scripts/build-inventory.py --check e confira o prefixo informado.\n' "$status" >&2
        exit "$status"
    fi
fi
shift

SCRIPT_DIR=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd)
REPO_ROOT=$(CDPATH='' cd -- "$SCRIPT_DIR/.." && pwd)
PREFIX="${PREFIX:-$HOME/.local}"

while [ "$#" -gt 0 ]; do
    case "$1" in
        --repo) REPO_ROOT="$2"; shift 2 ;;
        --prefix) PREFIX="$2"; shift 2 ;;
        -h | --help)
            echo "uso: install/verify.sh [--repo DIR] [--prefix DIR]"
            exit 0
            ;;
        *) echo "ERRO: argumento desconhecido: $1" >&2; exit 2 ;;
    esac
done

failures=0

echo "== sintaxe shell =="
find "$REPO_ROOT" -path '*/.git' -prune -o -path '*/node_modules' -prune -o -name '*.sh' -type f -print |
while IFS= read -r file; do
    sh -n "$file" || {
        echo "FALHA: sh -n $file"
        exit 1
    }
done || failures=$((failures + 1))

echo "== compilacao Python =="
python3 - "$REPO_ROOT" <<'PY' || failures=$((failures + 1))
import compileall
import sys
from pathlib import Path

root = Path(sys.argv[1])
ok = True
for path in sorted(root.rglob("*.py")):
    if any(part in {".git", "node_modules", ".venv", "dist", "coverage"} for part in path.parts):
        continue
    try:
        compile(path.read_text(encoding="utf-8"), str(path), "exec")
    except SyntaxError as exc:
        print(f"FALHA: {path}: {exc}")
        ok = False
sys.exit(0 if ok else 1)
PY

echo "== self-test do guard MANTIS =="
python3 -B "$REPO_ROOT/packages/mantis-guard/hook/mantis_repo_guard.py" --self-test || failures=$((failures + 1))

echo "== inventario reproduzivel =="
if ! python3 -B "$REPO_ROOT/scripts/build-inventory.py" --check >/dev/null 2>&1; then
    echo "[ERRO] Inventário divergente. Próximo passo: regenere com python3 scripts/build-inventory.py."
    failures=$((failures + 1))
fi

if [ -d "$PREFIX/lib/agent-code-toolkit" ]; then
    echo "== instalacao em $PREFIX =="
    python3 -B "$REPO_ROOT/install/verify.py" --prefix "$PREFIX" || failures=$((failures + 1))
else
    echo "AVISO: nenhuma instalacao encontrada em $PREFIX (verificacao de instalacao ignorada)"
fi

if [ "$failures" -gt 0 ]; then
    echo "verify: FAIL ($failures etapa(s))"
    exit 1
fi
echo "verify: PASS"
