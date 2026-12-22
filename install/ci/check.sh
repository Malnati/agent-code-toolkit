#!/bin/sh
# Run against the checked-out revision, outside the toolkit's own bundle.
set -eu
bundle=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd)
ci_temp=$(mktemp -d)
trap 'rm -rf "$ci_temp"' EXIT
mkdir "$ci_temp/source"
git -C "$bundle/.." ls-files --cached -z -- . ':(exclude).agent-code-toolkit' \
    ':(exclude).github/workflows/agent-code-toolkit-v*.yml' > "$ci_temp/files"
git -C "$bundle/.." checkout-index --prefix="$ci_temp/source/" --stdin -z < "$ci_temp/files"
PREFIX="$ci_temp/tools"
export DRY_RUN=0
. "$bundle/install/lib/common.sh"
. "$bundle/install/pins.sh"
. "$bundle/install/lib/tools.sh"
mkdir -p "$PREFIX/bin"
PATH="$PREFIX/bin:$PATH"
export PATH
install_ls_lint
if [ -d "$bundle/rules" ]; then
    install_ast_grep
fi
if [ -f "$bundle/rules/python.yml" ]; then
    install_python_tools
fi
if [ -d "$bundle/packages/mcp-python-security" ]; then
    export UV_PROJECT_ENVIRONMENT="$ci_temp/security"
    export PYTHON_SECURITY_TOOL_DIR="$PREFIX/bin" OFFLINE_CACHE_DIR="$ci_temp/db"
    uv sync --locked --no-dev --python 3.12 --project "$bundle/packages/mcp-python-security"
    if [ -f "$bundle/scripts/setup-python-security-tools.sh" ]; then
        sh "$bundle/scripts/setup-python-security-tools.sh"
    fi
    export TOOLKIT_SECURITY_CLI="$ci_temp/security/bin/mcp-python-security"
    unset UV_PROJECT_ENVIRONMENT
fi
python3 -B "$bundle/run-checks.py" "$ci_temp/source"
