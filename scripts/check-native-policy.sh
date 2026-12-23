#!/bin/sh
# Check the pinned CLI in a disposable HOME. Provision the archive separately.
set -eu
umask 077
unset GH_TOKEN GITHUB_TOKEN AGENT_CODE_TOOLKIT_PAT
# Strip any project-specific PAT before invoking tools.
for pat_name in $(/usr/bin/awk 'BEGIN {for (k in ENVIRON) if (k ~ /^[a-zA-Z_][a-zA-Z0-9_]*_PAT$/) print k}'); do
    unset "$pat_name"
done
export PATH=/usr/bin:/bin LC_ALL=C

probe() {
    expected=$1
    shift
    env -i PATH=/usr/bin:/bin HOME="$work/home" CODEX_HOME="$work/home" LANG=C.UTF-8 \
        timeout 30 "$work/runtime/bin/codex" execpolicy check --rules "$work/policy.rules" \
        -- "$@" > "$work/response" || return "$?"
    jq -se --arg mode "$expected" '
        length == 1 and
        (if $mode == "deny" then .[0].decision == "forbidden"
         else .[0].matchedRules == [] end)
    ' "$work/response" || return 1
}

check_policy() (
    [ "$#" = 0 ] && [ "$(uname -s)" = Linux ] || exit 2
    case "$(uname -m)" in
        x86_64) arch=linux-amd64 ;;
        aarch64) arch=linux-arm64 ;;
        *) exit 2 ;;
    esac
    archive=${TOOLKIT_CODEX_ARCHIVE:-}
    case "$archive" in /*) ;; *) exit 2 ;; esac
    [ -f "$archive" ] && [ ! -L "$archive" ] || exit 2
    root=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd -P) || exit 2
    rules="$root/install/assets/codex/mantis-restricted.rules"
    lock="$root/manifest/sources.lock"
    for input in "$rules" "$lock"; do
        [ -f "$input" ] && [ -s "$input" ] && [ ! -L "$input" ] || exit 2
    done
    digest=$(jq -ser --arg arch "$arch" '
        select(length == 1)
        | [.[0].pinned_third_party[] | select(.name == "codex") | .assets[$arch]]
        | select(length == 1) | .[0] | select(test("^[a-f0-9]{64}\\z"))
    ' "$lock") || exit 2
    work=$(mktemp -d /tmp/toolkit-policy.XXXXXXXX) || exit 2
    trap 'rm -rf -- "${work:?}"' EXIT
    cd "$work" || exit 2
    mkdir home runtime || exit 2
    cp -- "$rules" policy.rules && cp -- "$archive" codex.tar.gz || exit 2
    actual=$(sha256sum < codex.tar.gz) || exit 2
    [ "${actual%% *}" = "$digest" ] || exit 2
    tar -xzf codex.tar.gz -C runtime --no-same-owner || exit 2
    [ -x runtime/bin/codex ] || exit 2
    probe deny grep -R example . || exit "$?"
    probe deny rg -t py example . || exit "$?"
    probe literal grep -F -- example notes.md || exit "$?"
    probe literal rg -F -- example notes.md || exit "$?"
    cmp -s "$rules" policy.rules || exit 2
)

rc=0
check_policy "$@" </dev/null >/dev/null 2>&1 || rc=$?
case "$rc" in
    0) printf '%s\n' '[LOG] Quatro casos de execpolicy aprovados. Próximo passo: registre a revisão e valide a instalação.' ;;
    1) printf '%s\n' '[ERRO] Resultado de execpolicy inválido. Próximo passo: confira os bloqueios estruturais e as consultas literais da política.' >&2 ;;
    2) printf '%s\n' '[ERRO] Política ou pacote indisponível. Próximo passo: confira TOOLKIT_CODEX_ARCHIVE, arquitetura, SHA-256, jq e regras do checkout.' >&2 ;;
    *) printf '[ERRO] Execução de execpolicy interrompida (%s). Próximo passo: confira o binário, os limites e a política do executor.\n' "$rc" >&2 ;;
esac
exit "$rc"
