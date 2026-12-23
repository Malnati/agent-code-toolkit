#!/bin/sh
# Run in the toolkit checkout, alongside the seven existing Framey checkouts.
set +x
set -eu
umask 077
unset pat toolkit_pat framey_pat GH_TOKEN GITHUB_TOKEN GITHUB_PAT
toolkit_pat=${AGENT_CODE_TOOLKIT_PAT-}
framey_pat=${ANEETY_FRAMEY_PAT-}
unset AGENT_CODE_TOOLKIT_PAT ANEETY_FRAMEY_PAT

fail() {
    printf '[ERRO] %s. Próximo passo: %s.\n' "$1" "$2" >&2
    exit 2
}

case "${1-}" in
    --check) check_only=yes ;;
    '') check_only=no ;;
    *) fail 'Opção inválida' 'use --check ou omita os argumentos' ;;
esac
[ "$#" -le 1 ] || fail 'Argumentos em excesso' 'confira a chamada'
workspace=$(CDPATH='' cd -- "$(dirname -- "$0")/../.." && pwd -P)
repos='Malnati/agent-code-toolkit Aneety/framey Aneety/framey-agents Aneety/framey-backend Aneety/framey-devops Aneety/framey-qa Aneety/framey-sspa Aneety/framey-website'
# Check every destination before sending any authorization header.
for slug in $repos; do
    dir="$workspace/${slug#*/}"
    url="https://github.com/$slug.git"
    [ ! -L "$dir" ] && [ "$(git -C "$dir" rev-parse --show-toplevel 2>/dev/null)" = "$dir" ] &&
        git -C "$dir" rev-parse --verify 'HEAD^{commit}' >/dev/null 2>&1 &&
        [ "$(git -C "$dir" remote get-url --all origin)" = "$url" ] &&
        [ "$(git -C "$dir" remote get-url --push --all origin)" = "$url" ] ||
        fail "Checkout inválido para $slug" 'confira a raiz, o HEAD e o origin HTTPS'
done

# Environment preparation can precede runtime injection of both PATs.
if [ "$check_only" = no ] && [ -z "$toolkit_pat$framey_pat" ]; then
    printf "%s\n" "[AVISO] Preparação local sem PATs. Use make cloud-check na sessão para confirmar o GitHub." >&2
    exec sh "$workspace/agent-code-toolkit/lab/cloud-runtime.sh" start
fi
case "$toolkit_pat" in ''|*[!a-zA-Z0-9_]*) fail 'AGENT_CODE_TOOLKIT_PAT ausente ou inválido' 'confira a variável do Cloud' ;; esac
case "$framey_pat" in ''|*[!a-zA-Z0-9_]*) fail 'ANEETY_FRAMEY_PAT ausente ou inválido' 'confira a variável do Cloud' ;; esac
oauth=no
for slug in $repos; do
    case "$slug" in
        Malnati/agent-code-toolkit) pat=$toolkit_pat ;;
        Aneety/*) pat=$framey_pat ;;
    esac
    # No curlrc, redirects, secrets in argv or response bodies on the terminal.
    result=$(printf 'Authorization: Bearer %s\n' "$pat" |
        curl -q -sS --max-time 30 --header @- --output /dev/null \
            --write-out '%{http_code} %header{x-oauth-client-id}' \
            "https://api.github.com/repos/$slug/git/ref/heads/main") || exit 1
    case "$result" in
        '200 ') ;;
        '200 '*) oauth=yes ;;
        *) printf '[ERRO] Leitura de %s recusada (HTTP %.3s). Próximo passo: confira o acesso ao GitHub.\n' "$slug" "$result" >&2
           exit 1 ;;
    esac
    printf '[LOG] Leitura de main confirmada para %s.\n' "$slug"
done
unset pat toolkit_pat framey_pat result
if [ "$oauth" = yes ]; then
    printf '%s\n' '[AVISO] GitHub indicou um aplicativo OAuth. A leitura não comprova os escopos dos PATs.' >&2
fi
[ "$check_only" = no ] || exit 0

cd "$workspace/agent-code-toolkit"
exec sh lab/cloud-runtime.sh start
