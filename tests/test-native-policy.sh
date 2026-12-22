#!/bin/sh
# A local archive stands in for the pinned Codex release. Never download in tests.
set -eu
umask 077
root=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd -P)
work=$(mktemp -d)
finish() {
    rc=$?
    rm -rf -- "${work:?}"
    if [ "$rc" = 0 ]; then
        printf '%s\n' '[LOG] Política nativa validada. Próximo passo: repita com o pacote oficial fixado.'
    else
        printf '[ERRO] Teste de política falhou (%s). Próximo passo: confira a fixture em tests/test-native-policy.sh.\n' "$rc" >&2
    fi
    exit "$rc"
}
trap finish EXIT
cases() (
    unset GH_TOKEN GITHUB_TOKEN AGENT_CODE_TOOLKIT_PAT ANEETY_FRAMEY_PAT
    export HOME="$work" PRE_COMMIT_HOME="$work/cache"
    export GIT_CONFIG_NOSYSTEM=1 GIT_CONFIG_GLOBAL=/dev/null GIT_ALLOW_PROTOCOL=file
    unset GIT_DIR GIT_INDEX_FILE GIT_WORK_TREE GIT_COMMON_DIR GIT_CONFIG_COUNT SKIP
    repo="$work/clone with spaces"
    git init -q --template= "$repo"
    cd "$repo" || exit 2
    mkdir -p manifest scripts install/assets/codex "$work/runtime/bin"
    gate=scripts/check-native-policy.sh
    if [ -f "$root/$gate" ]; then cp "$root/$gate" "$gate"; fi
    cp "$root/.pre-commit-config.yaml" .
    rules=install/assets/codex/mantis-restricted.rules
    printf 'success\n' > "$rules"
    cat > "$work/runtime/bin/codex" <<'STUB'
#!/bin/sh
set -eu
[ "$1 $2 $3" = 'execpolicy check --rules' ] && [ "$5" = -- ] || exit 34
[ -d "$CODEX_HOME" ] && [ "$HOME" = "$CODEX_HOME" ] || exit 35
[ -z "${GH_TOKEN-}${GITHUB_TOKEN-}${AGENT_CODE_TOOLKIT_PAT-}${ANEETY_FRAMEY_PAT-}" ] || exit 36
scenario=$(cat "$4")
shift 5
echo 'Traceback PRIVATE_FIXTURE' >&2
case "$*" in
    'grep -R example .') [ "$scenario" != command-error ] || exit 37 ;;
    'rg -t py example .')
        if [ "$scenario" = permitted ]; then echo '{"decision":"allow"}'; exit; fi ;;
    'grep -F -- example notes.md'|'rg -F -- example notes.md')
        if [ "$scenario" = invalid ]; then echo 'PRIVATE_FIXTURE'; exit; fi
        if [ "$scenario" = matched ]; then echo '{"matchedRules":[{}]}'; exit; fi
        echo '{"matchedRules":[]}'; exit ;;
    *) exit 38 ;;
esac
echo '{"decision":"forbidden"}'
STUB
    chmod 0755 "$work/runtime/bin/codex"
    archive="$work/codex release.tar.gz"
    tar -czf "$archive" -C "$work/runtime" bin
    digest=$(sha256sum < "$archive")
    jq -n --arg digest "${digest%% *}" \
        '{pinned_third_party:[{name:"codex",assets:{"linux-amd64":$digest,"linux-arm64":$digest}}]}' > manifest/sources.lock
    export TOOLKIT_CODEX_ARCHIVE="$archive"
    if [ "${TOOLKIT_GIT_INTEGRATION:-0}" = 1 ]; then
        git add -- .pre-commit-config.yaml manifest/sources.lock "$rules"
        pre-commit run toolkit-native-policy --hook-stage manual --all-files || exit 71
    fi
    for scenario in success command-error permitted invalid matched unavailable relative missing-policy tampered; do
        printf '%s\n' "$scenario" > "$rules"
        export TOOLKIT_CODEX_ARCHIVE="$archive"
        case "$scenario" in
            unavailable) TOOLKIT_CODEX_ARCHIVE="$work/absent" ;;
            relative) TOOLKIT_CODEX_ARCHIVE=relative.tar.gz ;;
            tampered) printf 'tampered\n' >> "$archive" ;;
            missing-policy) rm "$rules" ;;
        esac
        rc=0
        GH_TOKEN=synthetic GITHUB_TOKEN=synthetic AGENT_CODE_TOOLKIT_PAT=synthetic ANEETY_FRAMEY_PAT=synthetic \
            sh "$gate" > "$work/log" 2>&1 || rc=$?
        case "$scenario" in
            success) [ "$rc" = 0 ] || exit 81 ;;
            command-error) [ "$rc" = 37 ] || exit 82 ;;
            permitted|invalid|matched) [ "$rc" = 1 ] || exit 83 ;;
            *) [ "$rc" = 2 ] || exit 84 ;;
        esac
        test "$(wc -l < "$work/log")" -eq 1
        grep -Eq '^\[(LOG|ERRO)\] .+Próximo passo: ' "$work/log"
        if grep -Eq 'Traceback|PRIVATE_FIXTURE|synthetic' "$work/log"; then exit 85; fi
    done
)
cases >/dev/null 2>&1
