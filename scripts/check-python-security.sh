#!/bin/sh
set -eu

root=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd -P)
venv="$root/packages/mcp-python-security/.venv/bin"
server="$venv/mcp-python-security"
if [ "$#" = 0 ]; then
    # Preserve the JSON protocol and working-tree scope of the existing hook.
    if [ ! -x "$server" ]; then
        printf '%s\n' '[ERRO] Scanner ausente. Próximo passo: prepare a venv conforme docs/python-security.md.' >&2
        exit 1
    fi
    export ALLOWED_WORKSPACE_DIR="$root"
    exec "$server" --check . --severity HIGH
fi
network=user
if [ "$#" = 4 ] && [ "$4" = --sudo-net ]; then
    network=runner
    set -- "$1" "$2" "$3"
fi
expected=''
if [ "$1" = --offline-ci ] && [ "$#" = 3 ] && [ "$2" = --expect-commit ]; then
    expected=$3
    case "$expected" in
        *[!0-9a-f]*) expected='' ;;
    esac
    if [ "${#expected}" != 40 ] && [ "${#expected}" != 64 ]; then
        printf '%s\n' '[ERRO] SHA inválido. Próximo passo: forneça o SHA hexadecimal completo do candidato em minúsculas.' >&2
        exit 2
    fi
elif [ "$#" != 1 ] || [ "$1" != --offline-ci ]; then
    printf '%s\n' '[ERRO] Argumentos inválidos. Próximo passo: use --offline-ci [--expect-commit SHA] ou nenhum argumento para o checkout.' >&2
    exit 2
fi

# This mode is for a trusted Linux clone with pre-provisioned tools.
unset GH_TOKEN GITHUB_TOKEN ANEETY_FRAMEY_PAT AGENT_CODE_TOOLKIT_PAT
tools=${PYTHON_SECURITY_TOOL_DIR-}
cache=${OFFLINE_CACHE_DIR-}
isolate=$(command -v unshare) || isolate=''
lint=$(command -v shellcheck) || lint=''
for required in "$tools" "$cache" "$isolate" "$lint"; do
    case "$required" in
        /*) ;;
        *) printf '%s\n' '[ERRO] Preparação incompleta. Próximo passo: confira os diretórios absolutos, unshare e ShellCheck em docs/python-security.md.' >&2
           exit 2 ;;
    esac
done
for binary in "$server" "$venv/python" "$tools/ast-grep" "$tools/trivy"; do
    if [ ! -f "$binary" ] || [ ! -x "$binary" ]; then
        printf '[ERRO] Executável indisponível (%s). Próximo passo: refaça a preparação indicada em docs/python-security.md.\n' "${binary##*/}" >&2
        exit 2
    fi
done
if [ ! -s "$cache/db/trivy.db" ] || [ ! -s "$cache/db/metadata.json" ]; then
    printf '%s\n' '[ERRO] Base local do Trivy incompleta. Próximo passo: provisione a base antes da validação offline.' >&2
    exit 2
fi

umask 077
work=$(mktemp -d /tmp/toolkit-python.XXXXXXXX 2>/dev/null) || {
    printf '%s\n' '[ERRO] Área temporária indisponível. Próximo passo: confira espaço e permissões em /tmp.' >&2
    exit 1
}
trap 'rm -rf -- "${work:?}"' EXIT
parent_net=$(readlink /proc/self/ns/net 2>/dev/null) || parent_net=''
status=0
uid=$(/usr/bin/id -u)
gid=$(/usr/bin/id -g)
# Keep the environment of the child independent of Git, Python and user
# configuration. Only fixed stage markers and the commit ID travel back.
set -- /usr/bin/env -i PATH=/usr/bin:/bin HOME="$work" TMPDIR="$work" \
    PYTHON_SECURITY_TOOL_DIR="$tools" OFFLINE_CACHE_DIR="$cache" \
    TOOLKIT_PARENT_NET="$parent_net" PYTHONDONTWRITEBYTECODE=1 PYTHONNOUSERSITE=1 \
    GIT_CONFIG_NOSYSTEM=1 GIT_ALLOW_PROTOCOL=file
if [ "$network" = runner ]; then
    # Disposable runner only. Drop privileges before starting env or the shell.
    if [ "$uid" = 0 ] || [ "$gid" = 0 ]; then
        printf '%s\n' '[ERRO] Conta privilegiada. Próximo passo: use um executor descartável com usuário e grupo comuns.' >&2
        exit 2
    fi
    set -- /usr/bin/sudo -n /usr/bin/unshare --net --setgid "$gid" --setuid "$uid" "$@"
else
    set -- "$@" "$isolate" --user --map-current-user --net
fi
progress=$("$@" /bin/sh -eu -c '
        printf "net "
        test "$(id -u)" = "$5" && test "$(id -g)" = "$6" || exit 2
        child_net=$(readlink /proc/self/ns/net)
        test -n "$TOOLKIT_PARENT_NET" && test -n "$child_net" &&
            test "$child_net" != "$TOOLKIT_PARENT_NET" || exit 2
        unset TOOLKIT_PARENT_NET
        printf "head "
        cd "$1"
        commit=$(git rev-parse --verify "HEAD^{commit}")
        if [ -n "$4" ] && [ "$commit" != "$4" ]; then exit 2; fi
        printf "snapshot "
        export GIT_INDEX_FILE="$HOME/index"
        git -c core.sparseCheckout=false read-tree "$commit" >/dev/null
        git ls-files --stage >"$HOME/entries"
        grep_status=0
        grep -Eq "^(120000|160000) " "$HOME/entries" || grep_status=$?
        test "$grep_status" = 1
        git ls-files -- ".env" "*/.env" >"$HOME/private"
        test ! -s "$HOME/private"
        mkdir "$HOME/source"
        git -c core.sparseCheckout=false checkout-index --all --prefix="$HOME/source/" >/dev/null
        unset GIT_INDEX_FILE
        cd "$HOME/source"
        export ALLOWED_WORKSPACE_DIR="$PWD"
        export PYTHONPATH="$PWD/packages/mcp-python-security/src"
        printf "lint "
        "$2" -s sh -S warning scripts/setup-python-security-tools.sh scripts/check-python-security.sh >/dev/null
        printf "tests "
        "$3/python" -m pytest -q -p no:cacheprovider packages/mcp-python-security/tests >/dev/null
        printf "audit "
        "$3/mcp-python-security" --check . --severity HIGH >/dev/null
        printf "verify "
        final=$(git -C "$1" rev-parse --verify "HEAD^{commit}") || exit 2
        [ "$final" = "$commit" ] || exit 2
        printf "ok %s" "$commit"
    ' sh "$root" "$lint" "$venv" "$expected" "$uid" "$gid" </dev/null 2>/dev/null) || status=$?

case "$progress" in
    "net head snapshot lint tests audit verify ok "*)
        commit=${progress##* }
        if [ "$status" = 0 ] && printf '%s\n' "$commit" | grep -Eq '^([0-9a-f]{40}|[0-9a-f]{64})$'; then
            printf '[LOG] Segurança Python offline aprovada para %s. Próximo passo: registre o SHA e valide as demais etapas.\n' "$commit"
            exit 0
        fi
        advice='confira a revisão e o resultado do scanner' ;;
    "net head snapshot lint tests audit verify ") advice='o HEAD mudou ou ficou indisponível. Confirme a revisão e repita a validação' ;;
    "net head ") advice='compare o HEAD com o SHA esperado e execute no checkout correto' ;;
    "net head snapshot lint tests audit ") advice='revise os achados HIGH/CRITICAL e o banco local com o scanner Python' ;;
    "net head snapshot lint tests ") advice='execute os testes do MCP Python em ambiente isolado e corrija as falhas' ;;
    "net head snapshot lint ") advice='execute ShellCheck nos dois scripts de segurança Python' ;;
    "net head snapshot ") advice='confira HEAD, permissões, arquivos .env rastreados, links e submódulos' ;;
    "net ") advice='verifique a identidade do usuário e do grupo e o isolamento da rede' ;;
    *) if [ "$network" = runner ]; then
           advice='confira o provisionamento de rede do executor descartável'
       else
           advice='confira se o Linux permite namespaces de usuário e rede para esta conta'
       fi ;;
esac
if [ "$status" = 0 ]; then status=1; fi
printf '[ERRO] Segurança Python offline não aprovada (%s). Próximo passo: %s.\n' "$status" "$advice" >&2
exit "$status"
