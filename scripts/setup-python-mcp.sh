#!/bin/sh
# Opt-in registration on the operator's own Ubuntu account.
set -eu
umask 077
unset GH_TOKEN GITHUB_TOKEN AGENT_CODE_TOOLKIT_PAT
# Strip any project-specific PAT before invoking tools.
for pat_name in $(/usr/bin/awk 'BEGIN {for (k in ENVIRON) if (k ~ /^[a-zA-Z_][a-zA-Z0-9_]*_PAT$/) print k}'); do
    unset "$pat_name"
done
export PATH=/usr/bin:/bin
stage=conta

codex_cli() {
    env -i HOME="$HOME" CODEX_HOME="$HOME/.codex" PATH="$tools:/usr/bin:/bin" \
        LANG=C.UTF-8 timeout 60 "$tools/codex" mcp "$@"
}

registration() {
    catalog=$(codex_cli list --json) || return 2
    printf '%s\n' "$catalog" | jq -er --arg root "$root" --arg server "$server" \
        --arg tools "$tools" --arg state "$state" '
        if type != "array" then error("registry") else . end
        | [.[] | select(.name == "mcp-python-security")]
        | if length == 0 then "absent"
          elif length == 1 and .[0].enabled == true
            and .[0].transport.type == "stdio"
            and .[0].transport.command == "/usr/bin/env"
            and .[0].transport.args == ["-i", ("HOME=" + $state), "PATH=/usr/bin:/bin",
                ("PYTHON_SECURITY_TOOL_DIR=" + $tools), ("ALLOWED_WORKSPACE_DIR=" + $root), $server]
          then "configured"
          else error("conflict") end'
}

scanner_check() (
    [ -x "$server" ] && [ ! -L "$server" ] || exit 1
    cmp -s "$project/uv.lock" "$state/uv.lock" || exit 1
    sample=$(mktemp -d /tmp/toolkit-scanner.XXXXXXXX) || exit 1
    trap 'rm -rf -- "${sample:?}"' EXIT
    cp "$project/src/mcp_python_security/__init__.py" "$sample/sample.py" || exit 1
    cd "$sample" || exit 1
    result=$(env -i HOME="$state" PATH=/usr/bin:/bin PYTHON_SECURITY_TOOL_DIR="$tools" \
        ALLOWED_WORKSPACE_DIR="$sample" timeout 90 "$server" --check . --severity HIGH) || exit 1
    printf '%s\n' "$result" | jq -se 'length == 1 and .[0].status == "PASS"'
)

prepare() {
    [ "$#" = 1 ] && [ "$(id -u)" != 0 ] || return 2
    case "$1" in --install|--check) ;; *) return 2 ;; esac
    [ "${CODEX_HOME:-$HOME/.codex}" = "$HOME/.codex" ] || return 2
    [ "$HOME" = "$(realpath -e "$HOME")" ] && [ "$(stat -c %u "$HOME")" = "$(id -u)" ] || return 2
    root=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd -P) || return 2
    project="$root/packages/mcp-python-security"
    tools="$HOME/.local/agent-code-toolkit/bin"
    state="$HOME/.local/share/agent-code-toolkit/python-security"
    server="$state/venv/bin/mcp-python-security"
    [ "$(realpath -m "$state")" = "$state" ] && [ ! -L "$HOME/.codex" ] &&
        [ ! -L "$HOME/.codex/config.toml" ] || return 2
    cd "$HOME" || return 2
    stage=dependências
    for tool in codex uv ast-grep; do [ -x "$tools/$tool" ] || return 2; done
    [ -f "$project/uv.lock" ] && [ -f "$project/pyproject.toml" ] || return 2
    command -v jq >/dev/null || return 2
    stage=registro
    current=$(registration) || return 2
    if [ "$current" = configured ]; then
        stage=scanner
        scanner_check || return 1
        return 0
    fi
    [ "$current" = absent ] && [ "$1" = --install ] || return 2
    stage=destino
    mkdir -p "${state%/*}" && mkdir -m 0700 "$state" || return 2
    stage=venv
    env -i HOME="$HOME" PATH="$tools:/usr/bin:/bin" UV_PROJECT_ENVIRONMENT="$state/venv" \
        timeout 300 "$tools/uv" sync --locked --no-dev --no-editable --python 3.12 \
        --project "$project" || return 1
    cp "$project/uv.lock" "$state/uv.lock" || return 1
    stage=scanner
    scanner_check || return 1
    stage=registro
    [ "$(registration)" = absent ] || return 2
    codex_cli add mcp-python-security -- /usr/bin/env -i "HOME=$state" PATH=/usr/bin:/bin \
        "PYTHON_SECURITY_TOOL_DIR=$tools" "ALLOWED_WORKSPACE_DIR=$root" "$server" || return 1
    [ "$(registration)" = configured ] || return 1
}

rc=0
prepare "$@" </dev/null >/dev/null 2>&1 || rc=$?
if [ "$rc" = 0 ]; then
    printf '%s\n' '[LOG] Registro e scanner Python conferidos. Próximo passo: abra nova sessão Codex, confira /mcp e teste snippet e arquivo.'
    exit 0
fi
case "$stage" in
    conta) advice='use --install ou --check na conta sem root, com HOME e CODEX_HOME padrão sem links' ;;
    dependências) advice='confira jq, o checkout e o deployment em ~/.local/agent-code-toolkit' ;;
    destino) advice='preserve o diretório python-security existente e confira docs/python-security.md antes de reinstalar' ;;
    venv) advice='confira uv, Python 3.12 e a rede. Preserve a venv parcial conforme docs/python-security.md' ;;
    scanner) advice='confira o lock, ast-grep e a venv privada antes de registrar' ;;
    *) advice='confira o registro mcp-python-security na CLI Codex e preserve qualquer configuração anterior' ;;
esac
printf '[ERRO] Preparação do MCP Python falhou em %s. Próximo passo: %s.\n' "$stage" "$advice" >&2
exit "$rc"
