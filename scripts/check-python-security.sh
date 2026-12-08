#!/bin/sh
set -eu

root=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd)
server="$root/packages/mcp-python-security/.venv/bin/mcp-python-security"
if [ ! -x "$server" ]; then
    echo "Prepare o ambiente descrito em docs/python-security.md." >&2
    exit 1
fi
export ALLOWED_WORKSPACE_DIR="$root"
exec "$server" --check . --severity HIGH
