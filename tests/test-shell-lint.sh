#!/bin/sh
set -eu

root=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd)
work=$(mktemp -d)
trap 'rm -rf -- "${work:?}"' EXIT
mkdir "$work/path" "$work/repo"
mock_path="$work/path"
linter="$root/.github/scripts/lint-shell.sh"
sh_bin=$(command -v sh)
for utility in git head mktemp rm xargs sh; do
    ln -s "$(command -v "$utility")" "$mock_path/$utility"
done
cd "$work/repo"
git init -q
mkdir -p bin packages/example/node_modules
printf '#!/bin/sh\n' >bin/wrapper
printf '#!/usr/bin/env python3\n' >bin/not-shell
printf '#!/usr/bin/env sh\n' >packages/example/run-isolated
printf '#!/bin/sh\n' >packages/example/node_modules/excluded.sh
printf '#!/bin/sh\n' >'script with spaces.sh'
newline_file='script with
newline.sh'
printf '#!/bin/sh\n' >"$newline_file"
git add -- bin/wrapper bin/not-shell packages/example/run-isolated 'script with spaces.sh' "$newline_file"

cat >"$work/checker" <<'MOCK'
#!/bin/sh
set -eu
[ "$#" -eq 8 ] && [ "$1 $2 $3 $4 $5 $6 $7" = '-s sh -S warning -e SC1091 --' ] || exit 90
printf '%s\n' "$8" >>"$EVENTS"
printf 'PRIVATE_FIXTURE\n' >&2
exit "$MOCK_LINT_STATUS"
MOCK
chmod +x "$work/checker"

run_case() {
    label=$1 installed=$2 lint_status=$3 expected=$4
    shift 4
    rm -f "$mock_path/shellcheck"
    if [ "$installed" = yes ]; then
        cp "$work/checker" "$mock_path/shellcheck"
    fi
    : >"$work/events"
    status=0
    PATH="$mock_path" EVENTS="$work/events" \
        MOCK_LINT_STATUS="$lint_status" "$sh_bin" "$linter" >"$work/output" 2>&1 || status=$?
    if [ "$status" != "$expected" ] || [ "$(cat "$work/events")" != "$(printf '%s\n' "$@")" ] ||
        [ "$(wc -l < "$work/output")" -ne 1 ] || grep -q 'PRIVATE_FIXTURE' "$work/output" ||
        ! grep -Eq '^\[(LOG|ERRO)\] .+Próximo passo: ' "$work/output"; then
        printf '[ERRO] Cenário %s falhou (esperado %s, recebido %s). Próximo passo: confira eventos e resumo de lint.\n' \
            "$label" "$expected" "$status" >&2
        exit 1
    fi
}

set -- bin/wrapper packages/example/run-isolated "$newline_file" 'script with spaces.sh'
run_case disponível yes 0 0 "$@"
run_case ausente no 0 1
run_case lint-falhou yes 17 1 bin/wrapper
TMPDIR="$work/missing" run_case temporário-indisponível yes 0 1

rm "$mock_path/git"
printf '#!/bin/sh\nprintf "PRIVATE_FIXTURE\\n" >&2\nexit 29\n' >"$mock_path/git"
chmod +x "$mock_path/git"
run_case git-falhou yes 0 29

# The Python security entrypoint uses a separate, trusted clone. Exercise
# its dispatcher with a file-only Git fixture and no real scanner or network.
if [ "$(uname -s)" = Linux ]; then
    (
        unset GIT_DIR GIT_INDEX_FILE GIT_WORK_TREE GIT_COMMON_DIR GIT_CONFIG_COUNT
        export GIT_CONFIG_NOSYSTEM=1 GIT_CONFIG_GLOBAL=/dev/null GIT_ALLOW_PROTOCOL=file
        fixture="$work/security fixture"
        clone="$fixture/checkout"
        package="$clone/packages/mcp-python-security"
        venv="$package/.venv/bin"
        helpers="$fixture/tools"
        cache="$fixture/cache"
        gate="$clone/scripts/check-python-security.sh"
        mkdir -p "$helpers" "$venv" "$cache/db" "$clone/scripts" "$package/tests"
        cp "$root/scripts/export-candidate.sh" "$clone/scripts/"
        # Replace only the absolute launcher in the private copy. Never run sudo in fixtures.
        sed -e 's@/usr/bin/sudo@"$PYTHON_SECURITY_TOOL_DIR/mock-sudo"@g' \
            -e 's@/usr/bin/date@"$PYTHON_SECURITY_TOOL_DIR/mock-clock"@g' \
            "$root/scripts/check-python-security.sh" > "$gate"
        cat > "$helpers/mock-sudo" <<'STUB'
#!/bin/sh
set -eu
[ "$1 $2 $3" = "-n /usr/bin/unshare --net" ] || exit 91
[ "$4 $5 $6 $7" = "--setgid $(id -g) --setuid $(id -u)" ] || exit 92
shift 7
[ "$1 $2" = "/usr/bin/env -i" ] || exit 93
[ -z "${GH_TOKEN-}${GITHUB_TOKEN-}" ] || exit 94
case "$(cat "$PYTHON_SECURITY_TOOL_DIR/scenario")" in
    runner-denied) exit 74 ;;
    runner-same) exec "$@" ;;
esac
for arg do
    shift
    case "$arg" in
        TOOLKIT_PARENT_NET=*) arg='TOOLKIT_PARENT_NET=fixture' ;;
    esac
    set -- "$@" "$arg"
done
exec "$@"
STUB
        cat > "$helpers/mock-clock" <<'STUB'
#!/bin/sh
set -eu
[ "$*" = '-u +%s' ] || exit 78
case "$(cat "$PYTHON_SECURITY_TOOL_DIR/scenario")" in
    clock-error) printf 'PRIVATE_FIXTURE\n' >&2; exit 79 ;;
    expires) if [ -s "$PYTHON_SECURITY_TOOL_DIR/events" ]; then echo 1767247200; exit; fi ;;
esac
echo 1767225600
STUB
        chmod 755 "$helpers/mock-sudo" "$helpers/mock-clock"
        touch "$clone/scripts/setup-python-security-tools.sh" "$package/tests/example.txt"
        printf 'tracked\n' > "$clone/input.txt"
        git init -q --template= "$clone"
        printf 'input.txt filter=fixture\n' > "$clone/.gitattributes"
        git -C "$clone" config filter.fixture.smudge 'sed s/tracked/changed/'
        printf 'public\n' > "$clone/.env.example"
        cp "$root/.pre-commit-config.yaml" "$clone/"
        git -C "$clone" add -- .pre-commit-config.yaml .gitattributes .env.example input.txt scripts packages/mcp-python-security/tests
        git -C "$clone" -c user.name=Fixture -c user.email=fixture@example.org commit -qm fixture
        head=$(git -C "$clone" rev-parse HEAD)
        printf 'private\n' > "$clone/.env"
        printf 'untracked\n' > "$clone/untracked.txt"
        printf 'staged\n' > "$clone/input.txt"
        git -C "$clone" add -- input.txt
        printf 'local\n' > "$clone/input.txt"
        before=$(git -C "$clone" write-tree)
        other=$(git -C "$clone" -c user.name=Fixture -c user.email=fixture@example.org \
            commit-tree "$before" -p "$head" -m concurrent)
        printf '%s\n' "$other" > "$helpers/other"
        git -C "$clone" replace "$(git -C "$clone" rev-parse "$head:input.txt")" \
            "$(git -C "$clone" rev-parse "$other:input.txt")"
        metadata="$cache/db/metadata.json"
        current='{"Version":2,"UpdatedAt":"2025-12-31T23:59:59.987654321Z","NextUpdate":"2026-01-01T06:00:00Z"}'
        cat > "$helpers/unshare" <<'STUB'
#!/bin/sh
set -eu
[ "$1 $2 $3" = "--user --map-current-user --net" ] || exit 80
[ -z "${GH_TOKEN-}${GITHUB_TOKEN-}${PYTHONSTARTUP-}" ] || exit 81
shift 3
case "$(cat "$PYTHON_SECURITY_TOOL_DIR/scenario")" in
    denied) printf 'PRIVATE_FIXTURE\n' >&2; exit 72 ;;
    unchanged) exec "$@" ;;
    noop) exit 0 ;;
esac
# Only this test double models a different parent namespace.
export TOOLKIT_PARENT_NET=fixture
exec "$@"
STUB
        cat > "$helpers/step" <<'STUB'
#!/bin/sh
set -eu
[ -z "${GH_TOKEN-}${GITHUB_TOKEN-}${PYTHONSTARTUP-}" ] || exit 82
[ "$(cat input.txt)" = tracked ] && [ "$(cat .env.example)" = public ] || exit 83
[ ! -e .env ] && [ ! -e untracked.txt ] && [ ! -e .git ] || exit 84
case "${0##*/}" in
    shellcheck) step=lint; [ "$1 $2 $3 $4" = "-s sh -S warning" ] || exit 85 ;;
    python) step=tests; [ "$1 $2" = "-m pytest" ] || exit 86 ;;
    mcp-python-security)
        step=audit
        [ "$*" = '--check . --severity HIGH' ] && [ "$ALLOWED_WORKSPACE_DIR" = "$PWD" ] || exit 87 ;;
    *) exit 88 ;;
esac
printf '%s\n' "$step" >> "$PYTHON_SECURITY_TOOL_DIR/events"
printf 'Traceback PRIVATE_FIXTURE\n' >&2
printf 'PRIVATE_FIXTURE\n'
scenario=$(cat "$PYTHON_SECURITY_TOOL_DIR/scenario")
if [ "$scenario" = "$step" ]; then exit 73; fi
if [ "$step" = audit ]; then
    case "$scenario" in
        replace-db) printf 'other\n' > "$OFFLINE_CACHE_DIR/db/trivy.db" ;;
        replace-json) printf ' \n' >> "$OFFLINE_CACHE_DIR/db/metadata.json" ;;
    esac
fi
if [ "$step" = audit ] && [ "$scenario" = moved ]; then
    git -C "$PYTHON_SECURITY_TOOL_DIR/../checkout" update-ref HEAD "$(cat "$PYTHON_SECURITY_TOOL_DIR/other")"
fi
exit 0
STUB
        chmod 755 "$helpers/unshare" "$helpers/step"
        for name in shellcheck ast-grep trivy; do cp "$helpers/step" "$helpers/$name"; done
        for name in python mcp-python-security; do cp "$helpers/step" "$venv/$name"; done

        if [ "${TOOLKIT_GIT_INTEGRATION:-0}" = 1 ]; then
            (
                cd "$clone" || exit 1
                unset SKIP
                export PRE_COMMIT_HOME="$fixture/cache-pre-commit"
                export PYTHON_SECURITY_TOOL_DIR="$helpers" OFFLINE_CACHE_DIR="$cache"
                printf '%s\n' "$current" > "$metadata"
                printf 'fixture\n' > "$cache/db/trivy.db"
                for scenario in pinned mismatch absent denied; do
                    expected=$head
                    case "$scenario" in
                        mismatch) expected=$other ;;
                        absent) expected='' ;;
                    esac
                    printf '%s\n' "$scenario" > "$helpers/scenario"
                    : > "$helpers/events"
                    status=0
                    PATH="$helpers:$PATH" TOOLKIT_EXPECT_COMMIT="$expected" \
                        pre-commit run toolkit-offline-security --hook-stage manual --all-files \
                        --verbose > "$fixture/hook-log" 2>&1 || status=$?
                    if [ "$scenario" = pinned ]; then
                        [ "$status" = 0 ] || exit 75
                        grep -Fq "Segurança Python offline aprovada para $head" "$fixture/hook-log"
                        test "$(paste -sd ' ' "$helpers/events")" = 'lint tests audit'
                    else
                        test "$status" != 0
                        grep -Fq 'Próximo passo:' "$fixture/hook-log"
                        test ! -s "$helpers/events"
                    fi
                    if grep -Eq 'PRIVATE_FIXTURE|Traceback' "$fixture/hook-log"; then exit 76; fi
                    test "$(git write-tree)" = "$before"
                    test "$(cat input.txt)" = local
                done
            )
        fi
        runner_cases='runner runner-denied runner-same'
        if [ "$(id -u)" = 0 ] || [ "$(id -g)" = 0 ]; then runner_cases=runner-root; fi
        for scenario in success pinned $runner_cases unpinned extra wrong shortened missing malformed moved lint tests audit denied unchanged noop database tool arguments \
            expired future absent bad-date bad-json wrong-schema multiple clock-error expires replace-db replace-json private-local private-prod symlink; do
            printf '%s\n' "$current" > "$metadata"
            printf 'fixture\n' > "$cache/db/trivy.db"
            printf '%s\n' "$scenario" > "$helpers/scenario"
            : > "$helpers/events"
            set -- --offline-ci
            case "$scenario" in
                unpinned) set -- --offline-ci --sudo-net ;;
                extra) set -- --offline-ci --expect-commit "$head" --sudo-net extra ;;
                runner|runner-*) set -- --offline-ci --expect-commit "$head" --sudo-net ;;
                pinned|moved) set -- --offline-ci --expect-commit "$head" ;;
                wrong) set -- --offline-ci --expect-commit "$other" ;;
                shortened) set -- --offline-ci --expect-commit "$(printf '%.10s' "$head")" ;;
                missing) set -- --offline-ci --expect-commit ;;
                malformed) set -- --offline-ci --expect-commit "HEAD^{commit}" ;;
                expired) sed -i 's/06:00:00/00:00:00/' "$metadata" ;;
                future) sed -i 's/2025-12-31T23:59:59/2026-01-01T00:01:00/' "$metadata" ;;
                absent) printf '{}\n' > "$metadata" ;;
                bad-date) sed -i 's/2025-12-31/2025-02-31/' "$metadata" ;;
                bad-json) printf 'PRIVATE_FIXTURE\n' > "$metadata" ;;
                wrong-schema) sed -i 's/"Version":2/"Version":1/' "$metadata" ;;
                multiple) printf '%s\n' "$current" >> "$metadata" ;;
                database) mv "$cache/db/trivy.db" "$cache/hidden" ;;
                tool) chmod -x "$helpers/trivy" ;;
                arguments) set -- --offline-ci unwanted ;;
                private-local|private-prod)
                    file=.env.local
                    if [ "$scenario" = private-prod ]; then file=nested/.env.production; fi
                    # A second index allows the same innocuous blob to exercise private path rejection.
                    temporary="$fixture/temporary-index"
                    GIT_INDEX_FILE="$temporary" git -C "$clone" read-tree "$head"
                    blob=$(git -C "$clone" rev-parse "$head:input.txt")
                    GIT_INDEX_FILE="$temporary" git -C "$clone" update-index --add --cacheinfo "100644,$blob,$file"
                    tree=$(GIT_INDEX_FILE="$temporary" git -C "$clone" write-tree)
                    private=$(git -C "$clone" -c user.name=Fixture -c user.email=fixture@example.org \
                        commit-tree "$tree" -p "$head" -m fixture)
                    git -C "$clone" update-ref HEAD "$private" "$head"
                    set -- --offline-ci --expect-commit "$private" ;;
                symlink)
                    ln -s input.txt "$clone/indirect"
                    git -C "$clone" add -- indirect
                    git -C "$clone" -c user.name=Fixture -c user.email=fixture@example.org commit -qm link --only -- indirect
                    before=$(git -C "$clone" write-tree) ;;
            esac
            status=0
            PATH="$helpers:$PATH" GH_TOKEN=synthetic GITHUB_TOKEN=synthetic PYTHONSTARTUP=synthetic \
                PYTHON_SECURITY_TOOL_DIR="$helpers" OFFLINE_CACHE_DIR="$cache" \
                sh "$gate" "$@" > "$fixture/output" 2>&1 || status=$?
            case "$scenario" in
                private-local|private-prod) git -C "$clone" update-ref HEAD "$head" "$private" ;;
                database) mv "$cache/hidden" "$cache/db/trivy.db" ;;
                tool) chmod +x "$helpers/trivy" ;;
            esac
            grep -q 'Próximo passo:' "$fixture/output"
            if grep -Eq 'PRIVATE_FIXTURE|synthetic|Traceback' "$fixture/output"; then exit 1; fi
            test "$(wc -l < "$fixture/output")" -eq 1
            case "$scenario" in
                expired|future|absent|bad-date|bad-json|wrong-schema|multiple|clock-error|expires|replace-db|replace-json)
                    test "$status" = 2
                    grep -q 'Trivy' "$fixture/output" ;;
                runner-denied) test "$status" = 74 ;;
                runner-same|runner-root|unpinned|extra) test "$status" = 2 ;;
                success|pinned|runner) test "$status" = 0; grep -q "$head" "$fixture/output" ;;
                wrong) test "$status" = 2; grep -q 'SHA esperado' "$fixture/output" ;;
                shortened|missing|malformed) test "$status" = 2 ;;
                moved)
                    test "$status" = 2
                    grep -q 'HEAD mudou' "$fixture/output"
                    git -C "$clone" update-ref HEAD "$head" "$other" ;;
                private-local|private-prod) test "$status" != 0; grep -Fq 'arquivos .env' "$fixture/output" ;;
                lint|tests|audit) test "$status" = 73 ;;
                denied) test "$status" = 72 ;;
                *) test "$status" != 0 ;;
            esac
            case "$scenario" in
                success|pinned|runner|moved|audit|expires|replace-db|replace-json) expected='lint tests audit' ;;
                tests) expected='lint tests' ;;
                lint) expected=lint ;;
                *) expected='' ;;
            esac
            test "$(paste -sd ' ' "$helpers/events")" = "$expected"
            test "$(git -C "$clone" write-tree)" = "$before"
            test "$(cat "$clone/input.txt")" = local
        done

        # No-argument pre-commit callers keep the scanner's JSON and exit status.
        cat > "$venv/mcp-python-security" <<'STUB'
#!/bin/sh
[ "$ALLOWED_WORKSPACE_DIR" = "$EXPECTED" ] && [ "$*" = '--check . --severity HIGH' ] || exit 89
printf '{"result":%s}\n' "$CODE"
exit "$CODE"
STUB
        for code in 0 1 2; do
            status=0
            CODE="$code" EXPECTED="$(CDPATH='' cd "$clone" && pwd -P)" sh "$gate" > "$fixture/output" || status=$?
            test "$status" = "$code"
            test "$(cat "$fixture/output")" = "{\"result\":$code}"
        done
    )
fi
