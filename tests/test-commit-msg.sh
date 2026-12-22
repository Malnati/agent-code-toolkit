#!/bin/sh
# Use a private clone and synthetic messages. Only the final diagnosis is public.
set -eu
if [ "$#" = 0 ]; then
    rc=0
    sh "$0" --fixture >/dev/null 2>&1 || rc=$?
    case "$rc" in
        0) printf '%s\n' '[LOG] commit-msg validado. Próximo passo: confira a instalação no clone autorizado.' ;;
        71) printf '%s\n' '[ERRO] Git aceitou mensagem proibida. Próximo passo: confira a etapa commit-msg e o scanner offline.' >&2 ;;
        *) printf '[ERRO] Falha no teste commit-msg (%s). Próximo passo: confira a etapa correspondente em tests/test-commit-msg.sh.\n' "$rc" >&2 ;;
    esac
    exit "$rc"
fi
[ "$#" = 1 ] && [ "$1" = --fixture ] || exit 2
root=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd -P)
umask 077
work=$(mktemp -d)
stage=10
finish() {
    status=$?
    rm -rf -- "${work:?}"
    if [ "$status" = 1 ]; then exit "$stage"; fi
    exit "$status"
}
trap finish EXIT
unset GH_TOKEN GITHUB_TOKEN AGENT_CODE_TOOLKIT_PAT ANEETY_FRAMEY_PAT
unset GIT_DIR GIT_INDEX_FILE GIT_WORK_TREE GIT_COMMON_DIR GIT_CONFIG_COUNT SKIP
export GIT_CONFIG_NOSYSTEM=1 GIT_CONFIG_GLOBAL=/dev/null GIT_ALLOW_PROTOCOL=file
export HOME="$work" PRE_COMMIT_HOME="$work/cache"
repo="$work/clone with spaces"
stage=11
git init -q --template= "$repo"
cd "$repo"
git config user.name Fixture
git config user.email fixture@example.org
stage=12
cp "$root/.pre-commit-config.yaml" .
git add -- .pre-commit-config.yaml
mkdir -p scripts packages/mcp-python-security/.venv/bin
scanner=packages/mcp-python-security/.venv/bin/detect-secrets-hook
gate=scripts/check-commit-msg.sh
if [ -f "$root/$gate" ]; then cp "$root/$gate" "$gate"; fi
key=$(printf '%s%s%s' '-----BEGIN ' 'PRIVATE KEY' '-----')
if [ "${TOOLKIT_GIT_INTEGRATION:-0}" = 1 ]; then
    stage=13
    binary=$(command -v detect-secrets-hook) || exit 14
    test -x "$binary" || exit 15
    ln -s "$binary" "$scanner"
    pre-commit validate-config || exit 60
    pre-commit install --hook-type commit-msg || exit 61
    printf 'Corrige a validação local\n' > .git/COMMIT_EDITMSG
    sh "$gate" .git/COMMIT_EDITMSG || exit $((30 + $?))
    git commit -qm 'Corrige a validação local' -m 'Preserva acentuação e múltiplas linhas.' || exit 62
    stage=16
    tip=$(git rev-parse HEAD)
    index=0
    for invalid in "$key" "$key # pragma: allowlist secret" '   '; do
        index=$((index + 1))
        if git commit --allow-empty --allow-empty-message -qm "$invalid" >"$work/log" 2>&1; then
            exit $((70 + index))
        fi
        grep -q 'Próximo passo:' "$work/log" || exit $((75 + index))
        if grep -Fq -- "$key" "$work/log"; then exit 79; fi
        [ "$(git rev-parse HEAD)" = "$tip" ] || exit 65
    done
    pre-commit uninstall --hook-type commit-msg || exit 63
    test ! -e .git/hooks/commit-msg || exit 64
    rm "$scanner" || exit 66
fi

stage=17
cat > "$scanner" <<'STUB'
#!/bin/sh
set -eu
[ "$#" = 4 ]
[ "$1 $2 $3" = '--no-verify --disable-filter detect_secrets.filters.allowlist.is_line_allowlisted' ]
[ -z "${GH_TOKEN-}${GITHUB_TOKEN-}${AGENT_CODE_TOOLKIT_PAT-}${ANEETY_FRAMEY_PAT-}${PYTHONPATH-}" ]
[ -f "$4" ]
[ -z "$(find . -mindepth 1 ! -name message.txt -print)" ]
printf 'Traceback PRIVATE_FIXTURE\n' >&2
printf 'PRIVATE_FIXTURE\n'
if grep -q 'scanner-error' "$4"; then exit 39; fi
if grep -q 'finding' "$4"; then exit 1; fi
STUB
chmod 755 "$scanner"
message=.git/COMMIT_EDITMSG
index=80
for scenario in valid multiline missing blank invalid-byte nul extra absent foreign link finding scanner-error scanner-missing; do
    index=$((index + 1))
    stage=$((index + 20))
    rm -f "$message"
    printf 'PRIVATE_FIXTURE\n' > "$message"
    set -- "$message"
    expected=2
    case "$scenario" in
        valid) expected=0 ;;
        multiline) printf '\nDetalhes técnicos.\n' >> "$message"; expected=0 ;;
        missing) set -- ;;
        blank) printf '    \n\t\n' > "$message" ;;
        invalid-byte) printf '\377\n' >> "$message" ;;
        nul) printf '\000\n' >> "$message" ;;
        extra) set -- "$message" other ;;
        absent) rm "$message" ;;
        foreign) cp "$message" other; set -- other ;;
        link) rm "$message"; ln -s ../other "$message" ;;
        finding) printf 'finding\n' >> "$message"; expected=1 ;;
        scanner-error) printf 'scanner-error\n' >> "$message"; expected=39 ;;
        scanner-missing) chmod 0644 "$scanner"; test ! -x "$scanner" ;;
    esac
    if [ -f "$message" ]; then cp "$message" "$work/original"; fi
    rc=0
    GH_TOKEN=synthetic GITHUB_TOKEN=synthetic AGENT_CODE_TOOLKIT_PAT=synthetic ANEETY_FRAMEY_PAT=synthetic \
        PYTHONPATH=synthetic sh "$gate" "$@" > "$work/log" 2>&1 || rc=$?
    [ "$rc" = "$expected" ] || exit "$index"
    [ "$(wc -l < "$work/log")" -eq 1 ] || exit 95
    grep -Eq '^\[(LOG|ERRO)\] .+Próximo passo: ' "$work/log" || exit 96
    if grep -Eq 'PRIVATE_FIXTURE|synthetic|Traceback' "$work/log"; then exit 79; fi
    if [ -f "$message" ]; then cmp -s "$work/original" "$message" || exit "$stage"; fi
done
