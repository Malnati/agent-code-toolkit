#!/bin/sh
# Run inside the networkless test service. Never write to a mounted checkout.
set -eu
umask 077
test ! -e /var/run/docker.sock
test ! -e /usr/local/share/ca-certificates/build.crt
test ! -e "$HOME/.codex/auth.json"
test ! -e "$PYTHON_SECURITY_TOOL_DIR/curl"
test -s "$OFFLINE_CACHE_DIR/db/trivy.db"
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
analyze-similarity --target tests/fixtures/similarity --output-dir "$work/python"
analyze-similarity --lang ts --target packages/similarity-typescript/src --output-dir "$work/ts"
test -s "$work/python/full_report.json" && test -s "$work/ts/full_report.json" || exit 1
server=$(codex mcp get mcp-python-security --json | jq -er 'select(.enabled).transport.command')
test "$server" = "$HOME/.local/agent-code-toolkit/lib/agent-code-toolkit/mcp-python-security/.venv/bin/mcp-python-security"
"$server" --check agent-code-toolkit/tests/fixtures/similarity --severity HIGH > "$work/result"
jq -e '.status == "PASS" and .error == null' "$work/result" >/dev/null
