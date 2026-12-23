#!/bin/sh
# Git supplies the message path. Keep both the text and scanner diagnostics private.
set -eu
umask 077
unset GH_TOKEN GITHUB_TOKEN AGENT_CODE_TOOLKIT_PAT
# Strip any project-specific PAT before invoking tools.
for pat_name in $(/usr/bin/awk 'BEGIN {for (k in ENVIRON) if (k ~ /^[a-zA-Z_][a-zA-Z0-9_]*_PAT$/) print k}'); do
    unset "$pat_name"
done
export PATH=/usr/bin:/bin LC_ALL=C

check_message() (
    [ "$#" = 1 ] && [ -f "$1" ] && [ ! -L "$1" ] || exit 2
    expected=$(git rev-parse --git-path COMMIT_EDITMSG) || exit 2
    [ ! -L "$expected" ] && [ "$(stat -c %h -- "$1")" = 1 ] || exit 2
    actual=$(realpath -e -- "$1") || exit 2
    [ "$actual" = "$(realpath -e -- "$expected")" ] || exit 2
    root=$(git rev-parse --show-toplevel) || exit 2
    scanner="$root/packages/mcp-python-security/.venv/bin/detect-secrets-hook"
    [ -f "$scanner" ] && [ -x "$scanner" ] || exit 2

    work=$(mktemp -d /tmp/toolkit-message.XXXXXXXX) || exit 2
    trap 'rm -rf -- "${work:?}"' EXIT
    cd "$work" || exit 2
    iconv -f UTF-8 -t UTF-8 < "$actual" > message.txt || exit 2
    tr -d '\000' < message.txt > clean || exit 2
    cmp -s clean message.txt && grep -q '[^[:space:]]' message.txt || exit 2
    rm clean || exit 2
    env -i HOME="$work" PATH=/usr/bin:/bin LANG=C.UTF-8 PYTHONDONTWRITEBYTECODE=1 \
        timeout 30 "$scanner" --no-verify \
        --disable-filter detect_secrets.filters.allowlist.is_line_allowlisted message.txt || exit "$?"
    cmp -s "$actual" message.txt || exit 2
)

rc=0
check_message "$@" </dev/null >/dev/null 2>&1 || rc=$?
case "$rc" in
    0) printf '%s\n' '[LOG] Mensagem verificada. Próximo passo: confira o commit antes de publicar.' ;;
    1) printf '%s\n' '[ERRO] Scanner recusou a mensagem. Próximo passo: retire possíveis credenciais e tente o commit novamente.' >&2 ;;
    2) printf '%s\n' '[ERRO] Mensagem ou ambiente inválido. Próximo passo: confira COMMIT_EDITMSG, texto UTF-8 sem NUL e a venv de segurança.' >&2 ;;
    *) printf '[ERRO] Verificação interrompida (%s). Próximo passo: confira o scanner local e repita o commit.\n' "$rc" >&2 ;;
esac
exit "$rc"
