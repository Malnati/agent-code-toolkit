#!/bin/sh
set -eu

root=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd)
work=$(mktemp -d)
trap 'rm -rf -- "${work:?}"' EXIT
mkdir "$work/path" "$work/repo"
mock_path="$work/path"
linter="$root/.github/scripts/lint-shell.sh"
sh_bin=$(command -v sh)
for utility in git head cp mktemp rm xargs sh; do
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

cat >"$mock_path/uname" <<'MOCK'
#!/bin/sh
printf '%s\n' "$MOCK_OS"
MOCK
cat >"$mock_path/brew" <<'MOCK'
#!/bin/sh
set -eu
[ "$*" = 'install shellcheck' ]
printf '%s\n' brew >>"$EVENTS"
case "$MOCK_INSTALL" in
    success) cp "$MOCK_CHECKER" "$MOCK_PATH/shellcheck" ;;
    noop) ;;
    fail) exit 23 ;;
esac
MOCK
cat >"$work/checker" <<'MOCK'
#!/bin/sh
set -eu
[ "$#" -eq 8 ] && [ "$1 $2 $3 $4 $5 $6 $7" = '-s sh -S warning -e SC1091 --' ] || exit 90
printf '%s\n' "$8" >>"$EVENTS"
exit "$MOCK_LINT_STATUS"
MOCK
chmod +x "$mock_path/uname" "$mock_path/brew" "$work/checker"

run_case() {
    label=$1 os=$2 installed=$3 install_result=$4 lint_status=$5 expected=$6
    shift 6
    rm -f "$mock_path/shellcheck"
    if [ "$installed" = yes ]; then
        cp "$work/checker" "$mock_path/shellcheck"
    fi
    : >"$work/events"
    status=0
    PATH="$mock_path" MOCK_PATH="$mock_path" MOCK_CHECKER="$work/checker" \
        EVENTS="$work/events" MOCK_OS="$os" MOCK_INSTALL="$install_result" \
        MOCK_LINT_STATUS="$lint_status" "$sh_bin" "$linter" >"$work/output" 2>&1 || status=$?
    if [ "$status" != "$expected" ] || [ "$(cat "$work/events")" != "$(printf '%s\n' "$@")" ]; then
        printf '%s: esperado código %s; recebido %s\n' "$label" "$expected" "$status" >&2
        cat "$work/output" "$work/events" >&2
        exit 1
    fi
}

set -- bin/wrapper packages/example/run-isolated "$newline_file" 'script with spaces.sh'
run_case disponível Darwin yes fail 0 0 "$@"
run_case instalação Darwin no success 0 0 brew "$@"
run_case instalação-falhou Darwin no fail 0 23 brew
run_case binário-ausente Darwin no noop 0 1 brew
run_case ausente-no-linux Linux no fail 0 1
run_case lint-falhou Linux yes fail 17 1 bin/wrapper

rm "$mock_path/git"
printf '#!/bin/sh\nexit 29\n' >"$mock_path/git"
chmod +x "$mock_path/git"
run_case git-falhou Linux yes fail 0 29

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
        # Replace only the absolute launcher in the private copy. Never run sudo in fixtures.
        sed 's@/usr/bin/sudo@"$PYTHON_SECURITY_TOOL_DIR/mock-sudo"@g' \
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
        chmod 755 "$helpers/mock-sudo"
        touch "$clone/scripts/setup-python-security-tools.sh" "$package/tests/example.txt"
        printf 'tracked\n' > "$clone/input.txt"
        git init -q --template= "$clone"
        git -C "$clone" add -- input.txt scripts packages/mcp-python-security/tests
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
        printf 'fixture\n' > "$cache/db/trivy.db"
        printf '{}\n' > "$cache/db/metadata.json"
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
[ "$(cat input.txt)" = tracked ] || exit 83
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
if [ "$step" = audit ] && [ "$scenario" = moved ]; then
    git -C "$PYTHON_SECURITY_TOOL_DIR/../checkout" update-ref HEAD "$(cat "$PYTHON_SECURITY_TOOL_DIR/other")"
fi
exit 0
STUB
        chmod 755 "$helpers/unshare" "$helpers/step"
        for name in shellcheck ast-grep trivy; do cp "$helpers/step" "$helpers/$name"; done
        for name in python mcp-python-security; do cp "$helpers/step" "$venv/$name"; done

        runner_cases='runner runner-denied runner-same'
        if [ "$(id -u)" = 0 ] || [ "$(id -g)" = 0 ]; then runner_cases=runner-root; fi
        for scenario in success pinned $runner_cases unpinned extra wrong shortened missing malformed moved lint tests audit denied unchanged noop database tool arguments symlink; do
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
                database) mv "$cache/db/trivy.db" "$cache/hidden" ;;
                tool) chmod -x "$helpers/trivy" ;;
                arguments) set -- --offline-ci unwanted ;;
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
                database) mv "$cache/hidden" "$cache/db/trivy.db" ;;
                tool) chmod +x "$helpers/trivy" ;;
            esac
            grep -q 'Próximo passo:' "$fixture/output"
            if grep -Eq 'PRIVATE_FIXTURE|synthetic|Traceback' "$fixture/output"; then exit 1; fi
            test "$(wc -l < "$fixture/output")" -eq 1
            case "$scenario" in
                runner-denied) test "$status" = 74 ;;
                runner-same|runner-root|unpinned|extra) test "$status" = 2 ;;
                success|pinned|runner) test "$status" = 0; grep -q "$head" "$fixture/output" ;;
                wrong) test "$status" = 2; grep -q 'SHA esperado' "$fixture/output" ;;
                shortened|missing|malformed) test "$status" = 2 ;;
                moved)
                    test "$status" = 2
                    grep -q 'HEAD mudou' "$fixture/output"
                    git -C "$clone" update-ref HEAD "$head" "$other" ;;
                lint|tests|audit) test "$status" = 73 ;;
                denied) test "$status" = 72 ;;
                *) test "$status" != 0 ;;
            esac
            case "$scenario" in
                success|pinned|runner|moved|audit) expected='lint tests audit' ;;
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
