#!/bin/sh
# Use Git's own index, including the temporary one prepared for partial commits.
set -eu
index_cases() (
    unset GH_TOKEN GITHUB_TOKEN ANEETY_FRAMEY_PAT AGENT_CODE_TOOLKIT_PAT
    unset GIT_DIR GIT_INDEX_FILE GIT_WORK_TREE GIT_COMMON_DIR GIT_CONFIG_COUNT SKIP
    export GIT_CONFIG_NOSYSTEM=1 GIT_CONFIG_GLOBAL=/dev/null GIT_ALLOW_PROTOCOL=file
    export HOME="$work" PRE_COMMIT_HOME="$work/cache"
    repo="$work/clone with spaces"
    git init -q --template= "$repo"
    cd "$repo" || exit 2
    git config user.name Fixture
    git config user.email fixture@example.org
    mkdir -p scripts packages/mcp-python-security/.venv/bin
    cp "$root/.pre-commit-config.yaml" . || exit 51
    gate=scripts/check-index.sh
    if [ -f "$root/$gate" ]; then cp "$root/$gate" "$gate"; fi
    scanner=packages/mcp-python-security/.venv/bin/detect-secrets-hook
    printf 'ls:\n  .md: kebab-case\n' > .ls-lint.yml
    printf 'clean\n' > safe.md
    git add -- .pre-commit-config.yaml .ls-lint.yml safe.md
    git commit -qm base
    key=$(printf '%s%s%s' '-----BEGIN ' 'PRIVATE KEY' '-----')
    if [ "${TOOLKIT_GIT_INTEGRATION:-0}" = 1 ]; then
        binary=$(command -v detect-secrets-hook) || exit 52
        ln -s "$binary" "$scanner" || exit 53
        pre-commit install --hook-type pre-commit || exit 54
        printf '%s\n' "$key" > danger.md
        git add -- danger.md
        printf 'authorized\n' > safe.md
        git commit -qm partial --only -- safe.md || exit 55
        tip=$(git rev-parse HEAD)
        test "$(git show :danger.md)" = "$key" || exit 56
        if git commit -qm private > "$work/log" 2>&1; then exit 71; fi
        grep -q 'Próximo passo:' "$work/log"
        if grep -Fq -- "$key" "$work/log"; then exit 72; fi
        test "$(git rev-parse HEAD)" = "$tip"
        git restore --staged -- danger.md
        rm danger.md
        for path in WrongCase.md .env; do
            printf 'fixture\n' > "$path"
            git add -- "$path"
            if git commit -qm invalid > "$work/log" 2>&1; then exit 74; fi
            grep -q 'Próximo passo:' "$work/log"
            test "$(git rev-parse HEAD)" = "$tip"
            git restore --staged -- "$path"
            rm "$path"
        done
        printf 'example\n' > .env.example
        git add -- .env.example
        git commit -qm example || exit 57
        pre-commit uninstall --hook-type pre-commit || exit 58
        test ! -e .git/hooks/pre-commit || exit 59
        rm "$scanner"
    fi

    # A private file committed earlier must not escape an unrelated commit.
    touch .env
    git add -- .env
    git commit -qm legacy
    printf 'unrelated\n' > safe.md
    git add -- safe.md
    if sh "$gate" > "$work/log" 2>&1; then exit 75; fi
    grep -q 'arquivo privado' "$work/log" || exit 76
    git rm -q -- .env
    git commit -qm cleanup

    cat > "$scanner" <<'STUB'
#!/bin/sh
set -eu
[ "$1 $2 $3" = '--no-verify --disable-filter detect_secrets.filters.allowlist.is_line_allowlisted' ]
[ -z "${GH_TOKEN-}${GITHUB_TOKEN-}${AGENT_CODE_TOOLKIT_PAT-}${ANEETY_FRAMEY_PAT-}${PYTHONPATH-}" ]
shift 3
[ "$#" -gt 0 ]
printf 'Traceback PRIVATE_FIXTURE\n' >&2
for file do
    if grep -q 'PRIVATE_FIXTURE' "$file"; then exit 1; fi
done
STUB
    cat > "$work/ls-lint" <<'STUB'
#!/bin/sh
set -eu
[ -z "${GH_TOKEN-}${GITHUB_TOKEN-}${ANEETY_FRAMEY_PAT-}" ]
grep -q 'kebab-case' .ls-lint.yml
printf 'PRIVATE_FIXTURE\n' >&2
[ ! -f WrongCase.md ]
STUB
    chmod 755 "$scanner" "$work/ls-lint"
    printf 'invalid\n' > .ls-lint.yml
    step=80
    for scenario in clean partially-staged deletion secret later-secret invalid-name dot-env nested-env link missing lint-failed; do
        step=$((step + 1))
        git restore --staged -- .
        printf 'safe\n' > 'note with spaces.txt'
        git add -- 'note with spaces.txt'
        case "$scenario" in
            clean) ;;
            partially-staged) printf 'PRIVATE_FIXTURE\n' > 'note with spaces.txt' ;;
            deletion) git restore --staged -- 'note with spaces.txt'; git rm --cached -q -- safe.md ;;
            secret)
                printf 'PRIVATE_FIXTURE\n' > 'note with spaces.txt'
                git add -- 'note with spaces.txt'
                printf 'safe\n' > 'note with spaces.txt' ;;
            later-secret) printf 'PRIVATE_FIXTURE\n' > z.txt; git add -- z.txt ;;
            invalid-name) touch WrongCase.md; git add -- WrongCase.md ;;
            dot-env) touch .env; git add -- .env ;;
            nested-env) mkdir nested; touch nested/.env.prod; git add -- nested/.env.prod ;;
            link) ln -s safe.md link; git add -- link ;;
            missing) chmod 0644 "$scanner" ;;
            lint-failed) chmod 0755 "$scanner"; printf 'exit 1\n' >> "$work/ls-lint" ;;
        esac
        before=$(git write-tree)
        cp 'note with spaces.txt' "$work/original"
        rc=0
        PATH="$work:$PATH" GH_TOKEN=synthetic GITHUB_TOKEN=synthetic AGENT_CODE_TOOLKIT_PAT=synthetic \
            ANEETY_FRAMEY_PAT=synthetic PYTHONPATH=synthetic sh "$gate" > "$work/output" 2>&1 || rc=$?
        case "$scenario" in
            clean|partially-staged|deletion) [ "$rc" = 0 ] || exit "$step" ;;
            *) [ "$rc" != 0 ] || exit "$step" ;;
        esac
        [ "$(wc -l < "$work/output")" -eq 1 ]
        grep -Eq '^\[(LOG|ERRO)\] .+Próximo passo: ' "$work/output"
        if grep -Eq 'PRIVATE_FIXTURE|synthetic|Traceback' "$work/output"; then exit 73; fi
        test "$(git write-tree)" = "$before"
        cmp -s 'note with spaces.txt' "$work/original"
    done
)

root=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd -P)
umask 077
work=$(mktemp -d)
finish() {
    rc=$?
    rm -rf -- "${work:?}"
    if [ "$rc" = 0 ]; then
        printf '%s\n' '[LOG] Índice validado. Próximo passo: confira a instalação do pre-commit.'
    else
        printf '[ERRO] Cenário de índice reprovado (%s). Próximo passo: confira a fixture em tests/test-index.sh.\n' "$rc" >&2
    fi
    exit "$rc"
}
trap finish EXIT
index_cases > /dev/null 2>&1
