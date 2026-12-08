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
