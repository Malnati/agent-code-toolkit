#!/bin/sh
# Exercise the public entrypoint with local Git repositories and catalog fixtures.
set -eu
root=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd)
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
# Only synthetic paths are inspected. Keep global ignore rules out of the fixture.
(
    unset GIT_DIR GIT_WORK_TREE GIT_INDEX_FILE
    export GIT_CONFIG_NOSYSTEM=1 GIT_CONFIG_GLOBAL=/dev/null
    privacy="$tmp/private inputs"
    git init -q "$privacy" || exit 1
    cp "$root/.gitignore" "$privacy/.gitignore" || exit 1
    for path in .env .env.local .env.production .env.example environment.md; do
        status=0
        git -C "$privacy" -c core.excludesFile=/dev/null check-ignore -q -- "$path" || status=$?
        case "$path" in
            .env.example|environment.md) test "$status" = 1 || exit 1 ;;
            *) test "$status" = 0 || exit 1 ;;
        esac
    done
) >/dev/null 2>&1 || {
    printf '%s\n' '[ERRO] Proteção dos arquivos locais inconclusiva. Próximo passo: confira o Git e as exceções de .env no .gitignore.' >&2
    exit 1
}

target="$tmp/project with spaces"
git init -q "$target"
git -C "$target" remote add origin git@github.com:example/project.git
mkdir -p "$target/api/app" "$target/admin/conf" "$target/web/src"
printf 'from django.core.management import execute_from_command_line\n' > "$target/api/manage.py"
touch "$target/api/app/settings.py" "$target/admin/manage.py" "$target/admin/conf/settings.py"
printf "Django==5.2.6\\n" > "$target/admin/requirements.txt"
printf '{"dependencies":{"single-spa":"6.0.0"},"scripts":{"typecheck":"tsc -b"}}\n' > "$target/web/package.json"
touch "$target/web/src/app.ts" "$target/web/package-lock.json"
init() { "$root/bin/mantis-init" "$target" --template auto --profile adapt-existing "$@"; }
init --dry-run > "$tmp/plan"
grep -F 'single-spa' "$tmp/plan"
grep -F 'django' "$tmp/plan"
test ! -e "$target/.agent-code-toolkit"
test ! -e "$target/.github"
init
wf="$target/.github/workflows"
name=agent-code-toolkit-v0.1.1
official="$root/install/ci/workflows/$name.yml"
cmp "$wf/$name.yml" "$official"
python3 -B "$root/tests/check_ci_components.py" "$target/.agent-code-toolkit/run-checks.py"
profiles="$target/.agent-code-toolkit/profiles.json"
test "$(grep -c '"django"' "$profiles")" -eq 2
grep -F '"django-check"' "$profiles"
grep -F 'django-check: forneça' "$profiles"
grep -F '"mcp-python-security"' "$profiles"
grep -F '"single-spa"' "$profiles"
grep -F 'push:' "$official"
grep -F 'pull_request:' "$official"
git -C "$target" add -f .agent-code-toolkit .github
init
git -C "$target" diff --exit-code -- .github .agent-code-toolkit
printf 'user edit\r\n' > "$wf/$name.yml"
printf 'existing custom' > "$wf/$name-custom.yml"
init
cmp "$official" "$wf/$name.yml"
printf 'user edit\r\n' | cmp - "$wf/$name-custom-2.yml"
printf 'existing custom' | cmp - "$wf/$name-custom.yml"
printf 'legacy' > "$wf/agent-code-toolkit.yml"
init
printf 'legacy' | cmp - "$wf/agent-code-toolkit-custom.yml"
touch "$wf/agent-code-toolkit-v20.0.0.yml"
printf 'keep newer installation' > "$wf/$name.yml"
init
printf 'keep newer installation' | cmp - "$wf/$name.yml"
other="$tmp/other"
git init -q "$other"
git -C "$other" remote add origin https://gitlab.com/example/other.git
touch "$other/tool.py"
"$root/bin/mantis-init" "$other" --template auto --profile adapt-existing
test ! -e "$other/.github"
unknown="$tmp/unknown"
git init -q "$unknown"
git -C "$unknown" remote add origin https://github.com/example/unknown
touch "$unknown/source.rs"
"$root/bin/mantis-init" "$unknown" --template auto --profile adapt-existing
test ! -e "$unknown/.agent-code-toolkit"

# The installed layout carries its own historical catalog. No GitHub connection is needed.
prefix="$tmp/prefix"
lib="$prefix/lib/agent-code-toolkit"
share="$prefix/share/agent-code-toolkit"
mkdir -p "$prefix/bin" "$share/install" "$lib"
cp "$root/bin/code-check" "$root/bin/mantis-init" "$prefix/bin"
cp -R "$root/packages/mantis-guard" "$root/packages/agent-rules" "$lib"
cp -R "$root/install/ci" "$root/install/lib" "$root/install/codex-workspace.py" "$root/install/pins.sh" "$share/install"
catalog="$share/install/ci/workflows"
web="$tmp/versioned"
git init -q "$web"
git -C "$web" remote add origin https://github.com/example/versioned.git
touch "$web/main.ts"
installed_init() { "$prefix/bin/mantis-init" "$web" --template auto --profile adapt-existing "$@"; }
printf '# release 1.9\n' > "$catalog/agent-code-toolkit-v1.9.0.yml"
installed_init
dir="$web/.github/workflows"
test -f "$dir/agent-code-toolkit-v1.9.0.yml"
printf '# release 1.10\n' > "$catalog/agent-code-toolkit-v1.10.0.yml"
installed_init --dry-run
test -f "$dir/agent-code-toolkit-v1.9.0.yml"
installed_init
cmp "$catalog/agent-code-toolkit-v1.10.0.yml" "$dir/agent-code-toolkit-v1.10.0.yml"
test ! -e "$dir/agent-code-toolkit-v1.9.0.yml"
test ! -e "$dir/agent-code-toolkit-v1.9.0-custom.yml"
printf 'older custom' > "$dir/agent-code-toolkit-v1.9.0.yml"
installed_init
printf 'older custom' | cmp - "$dir/agent-code-toolkit-v1.9.0-custom.yml"
printf 'unknown old' > "$dir/agent-code-toolkit-v0.0.1.yml"
installed_init
printf 'unknown old' | cmp - "$dir/agent-code-toolkit-v0.0.1-custom.yml"

# The YAML is independent of the component plan. Add a single-spa workspace in place.
mkdir "$web/frontend"
printf '{"dependencies":{"single-spa":"6.0.0"},"scripts":{"typecheck":"tsc"}}\n' > "$web/frontend/package.json"
touch "$web/frontend/module.ts"
installed_init > "$tmp/refreshed"
grep -F 'single-spa' "$web/.agent-code-toolkit/profiles.json"
grep -F 'lockfile npm' "$tmp/refreshed"
cmp "$catalog/agent-code-toolkit-v1.10.0.yml" "$dir/agent-code-toolkit-v1.10.0.yml"

# The generated entry point uses local pinned analyzers when testing the runner offline.
if command -v ast-grep >/dev/null && command -v ls-lint >/dev/null; then
    clean="$tmp/runner-source"
    mkdir -p "$clean/frontend"
    cp "$web/.ls-lint.yml" "$clean"
    touch "$clean/main.ts" "$clean/frontend/module.ts"
    python3 -B "$web/.agent-code-toolkit/run-checks.py" "$clean"
    printf 'const bad = input as any;\n' > "$clean/frontend/module.ts"
    if python3 -B "$web/.agent-code-toolkit/run-checks.py" "$clean" > "$tmp/failed" 2>&1; then exit 1; fi
    grep -F 'ast-typescript' "$tmp/failed"
fi

# An unmanaged collision must be reported before rotating the workflow.
printf 'local helper' > "$web/.agent-code-toolkit/check.sh"
printf 'new edit' > "$dir/agent-code-toolkit-v1.10.0.yml"
if installed_init; then exit 1; fi
printf 'new edit' | cmp - "$dir/agent-code-toolkit-v1.10.0.yml"
test ! -e "$dir/agent-code-toolkit-v1.10.0-custom.yml"
unsafe="$tmp/unsafe"
git init -q "$unsafe"
git -C "$unsafe" remote add origin https://github.com/example/unsafe.git
touch "$unsafe/file.ts"
mkdir "$tmp/external"
ln -s "$tmp/external" "$unsafe/.github"
if "$root/bin/mantis-init" "$unsafe" --profile adapt-existing --template auto; then exit 1; fi
test ! -e "$tmp/external/workflows"
test ! -e "$unsafe/.agent-code-toolkit"

# Exercise both installer commands from a subdirectory without provisioning toolchains.
mkdir -p "$target/sub" "$tmp/home"
for verb in install upgrade; do
    HOME="$tmp/home" sh "$root/install/install.sh" "$verb" --repo "$target/sub" --dry-run > "$tmp/portable" 2>&1
    grep -F 'single-spa' "$tmp/portable"
    if [ "$(uname -s)" = Linux ] && [ "$(id -u)" != 0 ]; then
        for deployment in codex-vps codex-vps-development; do
            sh "$root/install/install.sh" "$verb" --deployment "$deployment" --target-user "$(id -un)" \
                --repo "$target/sub" --dry-run > "$tmp/vps"
            grep -F 'single-spa' "$tmp/vps"
        done
    fi
done

if [ "$(uname -s)" = Linux ] && [ "$(id -u)" != 0 ]; then
    for invalid in codex-vps-dev codex-vps-development-extra; do
        if sh "$root/install/install.sh" check --deployment "$invalid" --target-user "$(id -un)" \
            --repo "$target" > "$tmp/bad" 2>&1; then exit 1; fi
        grep -F 'Deployment desconhecido' "$tmp/bad"
    done
    for account in root nonexistent-toolkit-fixture; do
        if sh "$root/install/install.sh" check --deployment codex-vps-development --target-user "$account" \
            --repo "$target" > "$tmp/bad" 2>&1; then exit 1; fi
        grep -E 'não root|Usuário inexistente' "$tmp/bad"
    done
    if sh "$root/install/install.sh" check --deployment codex-vps --deployment codex-vps-development \
        --target-user "$(id -un)" > "$tmp/bad" 2>&1; then exit 1; fi
    grep -F 'apenas um deployment' "$tmp/bad"
fi

# Exercise the user-only dispatcher with a fake Ubuntu account, package
# database and isolated child. No real home, downloads or OS provisioning.
if [ "$(uname -s)" = Linux ]; then
    fixture="$tmp/upgrade fixture"
    account_home="$fixture/home"
    user_prefix="$account_home/.local/agent-code-toolkit"
    state="$user_prefix/share/agent-code-toolkit/state"
    mkdir -p "$fixture/bin" "$state" "$user_prefix/bin"
    touch "$state/install.json" "$user_prefix/bin/toolkit-doctor"
    chmod +x "$user_prefix/bin/toolkit-doctor"
    cat > "$fixture/bin/mock" <<'STUB'
#!/bin/sh
case "${0##*/}" in
    getent) printf 'fixture:x:1001:1001::%s:/bin/sh\n' "$FAKE_HOME" ;;
    id) printf '%s\n' "$FAKE_UID" ;;
    stat) printf '1001\n' ;;
    dpkg-query)
        [ "$MISSING" != "$3" ] || exit 1
        case "$2" in
            *Version*) printf '3.12.3' ;;
            *) printf 'installed' ;;
        esac ;;
    dpkg) [ "$2" = 3.12.3 ] && [ "$3" = ge ] && [ "$4" = 3.12 ] ;;
    apt-get|runuser) touch "$FAKE_HOME/privileged"; exit 91 ;;
    *) exit 92 ;;
esac
STUB
    chmod +x "$fixture/bin/mock"
    for tool in getent id stat dpkg-query dpkg apt-get runuser; do
        ln -s mock "$fixture/bin/$tool"
    done
    cat > "$fixture/install.sh" <<'STUB'
#!/bin/sh
set -eu
[ "$1" = --codex-vps-user ] && [ "$2" = upgrade ] || exit 80
[ "$CODEX_VPS_DEPLOYMENT" = codex-vps-development ]
[ "$3" = "$HOME/.local/agent-code-toolkit" ]
[ -z "${GH_TOKEN-}${CODEX_HOME-}${FAKE_HOME-}" ]
[ -z "$6" ] && [ -z "$7" ] || exit 81
[ "$8" = "$HOME/workspaces" ]
printf '%s\n' "$4" > "$HOME/child"
if [ "$4" = 1 ]; then
    printf '{ "sha256": "fixture" }\n'
else
    [ "$5" = "approved" ] || exit 82
    printf 'private child output\n'
fi
STUB
    for scenario in plan apply profile install repo other root missing absent duplicate child; do
        rm -f "$account_home/child"
        status=0
        (
            set -eu
            . "$root/install/lib/common.sh"
            . "$root/install/pins.sh"
            . "$root/install/lib/codex-vps.sh"
            export SCRIPT_DIR="$fixture" PATH="$fixture/bin:$PATH"
            export FAKE_HOME="$account_home" FAKE_UID=1001 MISSING='' GH_TOKEN=synthetic CODEX_HOME=/wrong
            verb=upgrade profile=codex-vps-development
            set -- --yes --approve-deps approved
            case "$scenario" in
                plan) set -- --dry-run ;;
                profile) profile=codex-vps ;;
                install) verb=install ;;
                repo) set -- "$@" --repo "$target" ;;
                other) FAKE_UID=1002 ;;
                root) FAKE_UID=0 ;;
                missing) MISSING=bubblewrap ;;
                absent) set -- "$@" --prefix "$account_home/absent" ;;
                duplicate) set -- "$@" --user-only ;;
                child) set -- --yes --approve-deps rejected ;;
            esac
            codex_vps "$verb" --deployment "$profile" --target-user fixture --user-only \
                --workspace-root "$account_home/workspaces" "$@"
        ) > "$tmp/dispatch" 2>&1 || status=$?
        test ! -e "$account_home/privileged"
        if grep -Eq 'synthetic|private child output|Traceback' "$tmp/dispatch"; then exit 1; fi
        case "$scenario" in
            plan) test "$status" = 0 && test "$(cat "$account_home/child")" = 1 || exit 1
                grep -q 'sha256' "$tmp/dispatch" ;;
            apply) test "$status" = 0 && test "$(cat "$account_home/child")" = 0 || exit 1
                grep -q 'Próximo passo:' "$tmp/dispatch" ;;
            child) test "$status" = 82
                grep -q 'Próximo passo:' "$tmp/dispatch" ;;
            *) test "$status" != 0
                test ! -e "$account_home/child"
                grep -q 'passo:' "$tmp/dispatch" ;;
        esac
    done
fi
