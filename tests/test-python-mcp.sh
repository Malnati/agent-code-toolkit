#!/bin/sh
# No network, no real configuration, no actual Codex child.
set -eu
umask 077
root=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd -P)
tmp=$(mktemp -d)
finish() {
    rc=$?
    rm -rf -- "${tmp:?}"
    if [ "$rc" = 0 ]; then
        printf '%s\n' '[LOG] Registro simulado validado. Próximo passo: confirme o ensaio Ubuntu descartável.'
    else
        printf '[ERRO] Registro simulado falhou (%s). Próximo passo: confira a fixture em tests/test-python-mcp.sh.\n' "$rc" >&2
    fi
    exit "$rc"
}
trap finish EXIT
cases() (
    fixture="$tmp/project with spaces"
    mkdir -p "$fixture/scripts" "$fixture/packages/mcp-python-security"
    gate=scripts/setup-python-mcp.sh
    test -f "$root/$gate" || exit 71
    cp "$root/$gate" "$fixture/$gate"
    cd "$fixture" || exit 2
    mkdir -p packages/mcp-python-security/src/mcp_python_security
    cp "$root/packages/mcp-python-security/src/mcp_python_security/__init__.py" packages/mcp-python-security/src/mcp_python_security/
    cp "$root/packages/mcp-python-security/uv.lock" packages/mcp-python-security/
    cp "$root/packages/mcp-python-security/pyproject.toml" packages/mcp-python-security/
    cat > "$tmp/codex" <<'STUB'
#!/bin/sh
set -eu
[ -z "${GH_TOKEN-}${GITHUB_TOKEN-}${AGENT_CODE_TOOLKIT_PAT-}${ANEETY_FRAMEY_PAT-}" ]
[ "$CODEX_HOME" = "$HOME/.codex" ]
echo 'PRIVATE_FIXTURE' >&2
case "$*" in
    'mcp list --json') cat "$HOME/list" ;;
    'mcp add mcp-python-security -- /usr/bin/env -i '*)
        if [ -e "$HOME/reject" ]; then exit 78; fi
        shift 4
        echo add >> "$HOME/events"
        jq -n --args '[{name:"mcp-python-security",enabled:true,transport:{type:"stdio",command:$ARGS.positional[0],args:$ARGS.positional[1:]}}]' -- "$@" > "$HOME/list" ;;
    *) exit 72 ;;
esac
STUB
    cat > "$tmp/uv" <<'STUB'
#!/bin/sh
set -eu
[ -z "${GH_TOKEN-}${GITHUB_TOKEN-}${AGENT_CODE_TOOLKIT_PAT-}${ANEETY_FRAMEY_PAT-}" ]
case "$*" in 'sync --locked --no-dev --no-editable --python 3.12 --project '*) ;; *) exit 73 ;; esac
echo sync >> "$HOME/events"
if [ -e "$HOME/offline" ]; then echo PRIVATE_FIXTURE >&2; exit 74; fi
mkdir -p "$UV_PROJECT_ENVIRONMENT/bin"
cp "$HOME/scanner" "$UV_PROJECT_ENVIRONMENT/bin/mcp-python-security"
STUB
    cat > "$tmp/scanner" <<'STUB'
#!/bin/sh
set -eu
[ -z "${GH_TOKEN-}${GITHUB_TOKEN-}${AGENT_CODE_TOOLKIT_PAT-}${ANEETY_FRAMEY_PAT-}" ]
[ -x "$PYTHON_SECURITY_TOOL_DIR/ast-grep" ] && [ -d "$ALLOWED_WORKSPACE_DIR" ] || exit 75
echo 'Traceback PRIVATE_FIXTURE' >&2
echo '{"status":"PASS"}'
STUB
    chmod 0755 "$tmp/codex" "$tmp/uv" "$tmp/scanner"
    for scenario in valid foreign disabled malformed offline reject link missing unknown; do
        export HOME="$tmp/account $scenario" CODEX_HOME="$tmp/account $scenario/.codex"
        tools="$HOME/.local/agent-code-toolkit/bin"
        mkdir -p "$tools" "$CODEX_HOME"
        cp "$tmp/codex" "$tmp/uv" "$tools/"
        cp "$tmp/scanner" "$HOME/scanner"
        cp "$tmp/scanner" "$tools/ast-grep"
        printf '[]\n' > "$HOME/list"
        : > "$HOME/events"
        mode=--install
        case "$scenario" in
            foreign) printf '[{"name":"mcp-python-security","enabled":true}]\n' > "$HOME/list" ;;
            disabled) printf '[{"name":"mcp-python-security","enabled":false}]\n' > "$HOME/list" ;;
            malformed) echo PRIVATE_FIXTURE > "$HOME/list" ;;
            offline) touch "$HOME/offline" ;;
            reject) touch "$HOME/reject" ;;
            link) ln -s "$tmp" "$HOME/.local/share" ;;
            missing) rm "$tools/ast-grep" ;;
            unknown) mode=--force ;;
        esac
        cp "$HOME/list" "$HOME/original"
        rc=0
        GH_TOKEN=synthetic GITHUB_TOKEN=synthetic ANEETY_FRAMEY_PAT=synthetic AGENT_CODE_TOOLKIT_PAT=synthetic \
            sh "$gate" "$mode" > "$tmp/log" 2>&1 || rc=$?
        test "$(wc -l < "$tmp/log")" -eq 1
        grep -Eq '^\[(LOG|ERRO)\] .+Próximo passo: ' "$tmp/log"
        if grep -Eq 'Traceback|PRIVATE_FIXTURE|synthetic' "$tmp/log"; then exit 76; fi
        if [ "$scenario" = valid ]; then
            test "$rc" = 0 || exit 81
            sh "$gate" --check || exit 82
            sh "$gate" --install || exit 83
            test "$(paste -sd ' ' "$HOME/events")" = 'sync add' || exit 84
            echo '[]' > "$HOME/list"
            if sh "$gate" --check; then exit 85; fi
        else
            [ "$rc" != 0 ] || exit 86
            cmp "$HOME/list" "$HOME/original"
            case "$scenario" in
                offline|reject) test "$(cat "$HOME/events")" = sync ;;
                *) test ! -s "$HOME/events" ;;
            esac
        fi
    done
)
cases >/dev/null 2>&1
