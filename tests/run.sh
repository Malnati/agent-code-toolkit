#!/bin/sh
# Bateria offline do toolkit. Apenas o relatorio final sai no terminal.
set -eu
SCRIPT_DIR=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd)
REPO_ROOT=$(CDPATH='' cd -- "$SCRIPT_DIR/.." && pwd)

syntax_check() {
    find "$REPO_ROOT" \( -name .git -o -name node_modules -o -name .venv \) -prune -o -name '*.sh' -type f -print |
    while IFS= read -r file; do
        sh -n "$file" || return 1
    done || return 1
    python3 -B - "$REPO_ROOT" <<'PY'
import sys
from pathlib import Path

root = Path(sys.argv[1])
for path in sorted(root.rglob("*.py")):
    if any(part in {".git", "node_modules", ".venv", "dist", "coverage"} for part in path.parts):
        continue
    compile(path.read_text(encoding="utf-8"), str(path), "exec")
PY
}

report_step() {
    name=$1
    shift
    if "$@" >/dev/null 2>&1; then
        passed=$((passed + 1))
    else
        failed="$failed $name($?)"
    fi
}

passed=0
failed=
report_step sintaxe syntax_check
if [ "${RUN_SIMILARITY:-0}" = 1 ]; then
    report_step similaridade-do-repositorio python3 -B "$REPO_ROOT/bin/analyze-similarity" \
        --target "$REPO_ROOT" --output-dir "$REPO_ROOT/.report/similarity"
fi
report_step ci-do-projeto sh "$SCRIPT_DIR/test-project-ci.sh"
report_step politica-nativa sh "$SCRIPT_DIR/test-native-policy.sh"
report_step scanner-opcional sh "$SCRIPT_DIR/test-python-mcp.sh"
report_step pacotes sh "$SCRIPT_DIR/test-packages.sh"
report_step pre-commit sh "$SCRIPT_DIR/test-index.sh"
report_step commit-msg sh "$SCRIPT_DIR/test-commit-msg.sh"
report_step lint-shell sh "$SCRIPT_DIR/test-shell-lint.sh"
report_step MANTIS python3 -B "$REPO_ROOT/packages/mantis-guard/hook/mantis_repo_guard.py" --self-test
report_step templates-consumidores sh "$SCRIPT_DIR/test-consumer-templates.sh"
report_step toolkit python3 -B "$SCRIPT_DIR/run_tests.py"
report_step instalador-MCP python3 -B -m unittest discover -s "$SCRIPT_DIR" -p 'test_mcp_install.py'
report_step hooks-MCP python3 -B "$SCRIPT_DIR/test_mcp_hook.py"
report_step codex-doctor python3 -B "$SCRIPT_DIR/test_codex_doctor.py"
report_step codex-deployment env PYTHONPATH="$REPO_ROOT" python3 -B "$SCRIPT_DIR/test_codex_deployment.py"
report_step workspace-Codex python3 -B "$SCRIPT_DIR/test_workspace.py"
report_step perfil-restrito python3 -B "$SCRIPT_DIR/test_mantis_validation.py"
report_step migracao-Framey python3 -B "$SCRIPT_DIR/test_framey_migration.py"
report_step gates-Python python3 -B -m unittest discover -s "$SCRIPT_DIR" -p 'test*deploy_sec*.py'
if [ -n "$failed" ]; then
    printf '[ERRO] Grupos de teste com falha:%s. Próximo passo: confira os testes dos grupos indicados com fixtures isoladas.\n' "$failed" >&2
    exit 1
fi
printf '[LOG] %s grupos de teste concluídos. Próximo passo: confira o inventário com sh install/verify.sh.\n' "$passed"
