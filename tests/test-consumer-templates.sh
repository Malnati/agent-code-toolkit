#!/bin/sh
set -eu
root=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd)
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
for template in django react docs; do
    target="$work/$template"
    mkdir "$target"
    python3 "$root/packages/mantis-guard/scripts/mantis_init_repo.py" "$target" --template "$template" --profile adapt-existing
    case "$template" in
        django) mkdir -p "$target/service/migrations"
                mkdir -p "$target/service/.pytest_cache" "$target/service/.ruff_cache"
                good=service/migrations/0001_initial.py
                bad=service/migrations/initial.py ;;
        react) good=App.lifecycle.tsx; bad=invalid-name.lifecycle.tsx ;;
        docs) good=team-guide.md; bad=WrongCase.md ;;
    esac
    touch "$target/$good"
    (cd "$target" && ls-lint)
    touch "$target/$bad"
    if (cd "$target" && ls-lint); then exit 1; fi
done
for pair in 'docs README.md' 'react App.tsx package.json' 'django manage.py app/migrations/0001_initial.py' 'automation deploy.sh check.py' 'mixed run.mjs test.py' 'runbooks docs/runbooks/RB-001-demo/guide.md'; do
    set -- $pair
    target="$work/auto-$1"
    expected="$1"
    shift
    for path do
        mkdir -p "$(dirname "$target/$path")"
        touch "$target/$path"
    done
    "$root/bin/mantis-init" "$target" --template auto --profile adapt-existing
    cmp "$target/.ls-lint.yml" "$root/packages/mantis-guard/templates/mantis-$expected/.ls-lint.yml"
    echo '# local' >> "$target/.ls-lint.yml"
    "$root/bin/mantis-init" "$target" --template auto --profile adapt-existing
    tail -1 "$target/.ls-lint.yml" | grep -Fx '# local'
done
mkdir "$work/unknown"
if "$root/bin/mantis-init" "$work/unknown" --template auto; then exit 1; fi
test ! -e "$work/unknown/AGENTS.md"

# Install only the existing Python pre-push on an isolated local clone.
# The mock checker and file-only remote keep the push test offline.
(
    unset GIT_DIR GIT_WORK_TREE GIT_INDEX_FILE GIT_COMMON_DIR GIT_CONFIG_COUNT
    unset GH_TOKEN GITHUB_TOKEN AGENT_CODE_TOOLKIT_PAT ANEETY_FRAMEY_PAT
    export GIT_CONFIG_NOSYSTEM=1 GIT_CONFIG_GLOBAL=/dev/null GIT_ALLOW_PROTOCOL=file
    export HOME="$work/home"
    GIT_CEILING_DIRECTORIES=$(CDPATH='' cd "$work" && pwd -P)
    export GIT_CEILING_DIRECTORIES
    mkdir -p "$HOME" "$work/mock"
    clone="$work/clone with spaces"
    remote="$work/destination.git"
    init="$root/bin/mantis-init"
    template="$root/packages/mantis-guard/templates/common/.githooks/pre-push"
    hooks="$clone/.git/hooks"
    installed="$hooks/pre-push"
    git init --template= -q "$clone"
    git init --template= --bare -q "$remote"
    git -C "$clone" remote add origin https://github.com/example/local-only.git
    mkdir -p "$clone/sub"
    printf 'ls:\n  .md: kebab-case\n' > "$clone/.ls-lint.yml"
    git -C "$clone" add -- .ls-lint.yml
    git -C "$clone" -c user.name=Fixture -c user.email=fixture@example.org commit -qm initial
    cp "$clone/.git/config" "$work/before"
    cat > "$work/mock/code-check" <<'STUB'
#!/bin/sh
[ "$#" = 1 ] && [ "$1" = . ] || exit 78
printf '%s\n' invoked >> "$CHECK_LOG"
exit "$CHECK_RESULT"
STUB
    chmod 755 "$work/mock/code-check"
    export PATH="$work/mock:$PATH" CHECK_LOG="$work/checks" CHECK_RESULT=0

    "$init" --local-pre-push plan "$clone/sub" > "$work/plan"
    grep -q 'Próximo passo:' "$work/plan"
    test ! -e "$installed"
    if "$init" --local-pre-push status "$clone" > "$work/absent" 2>&1; then exit 1; fi
    test ! -e "$installed"
    for action in install status install; do
        "$init" --local-pre-push "$action" "$clone/sub" > "$work/result"
        grep -q 'Próximo passo:' "$work/result"
        cmp "$template" "$installed"
        test -x "$installed"
    done
    test ! -e "$clone/.github"
    test ! -e "$clone/.agent-code-toolkit"
    test ! -e "$clone/AGENTS.md"
    cmp "$clone/.git/config" "$work/before"
    test -z "$(git -C "$clone" status --porcelain)"
    git -C "$clone" push -q "$remote" HEAD:refs/heads/main
    test "$(git -C "$remote" rev-parse refs/heads/main)" = "$(git -C "$clone" rev-parse HEAD)"
    for failure in 1 2; do
        if CHECK_RESULT="$failure" git -C "$clone" push -q "$remote" HEAD:refs/heads/rejected > "$work/rejected" 2>&1; then exit 1; fi
        if git -C "$remote" show-ref --verify --quiet refs/heads/rejected; then exit 1; fi
    done
    test "$(grep -c '^invoked$' "$CHECK_LOG")" = 3

    printf '# operator edit\n' >> "$installed"
    for action in plan status install remove; do
        if "$init" --local-pre-push "$action" "$clone" > "$work/edited" 2>&1; then exit 1; fi
        grep -q 'Próximo passo:' "$work/edited"
        grep -q 'operator edit' "$installed"
    done
    cat "$template" > "$installed"
    "$init" --local-pre-push remove "$clone"
    "$init" --local-pre-push remove "$clone"
    test ! -e "$installed"
    cmp "$clone/.git/config" "$work/before"

    # Existing hooks, including identical unmanaged copies, are never adopted.
    for kind in identical custom symlink; do
        case "$kind" in
            identical) cp "$template" "$installed" ;;
            custom) printf 'local' > "$installed" ;;
            symlink) ln -s "$template" "$installed" ;;
        esac
        for action in plan install status remove; do
            if "$init" --local-pre-push "$action" "$clone" > "$work/unmanaged" 2>&1; then exit 1; fi
            test -e "$installed"
        done
        rm "$installed"
    done
    mkdir "$work/external"
    git -C "$clone" config core.hooksPath "$work/external"
    for action in install remove; do
        if "$init" --local-pre-push "$action" "$clone" > "$work/configured" 2>&1; then exit 1; fi
        test "$(git -C "$clone" config core.hooksPath)" = "$work/external"
        test ! -e "$work/external/pre-push"
    done
    git -C "$clone" config --unset core.hooksPath
    git -C "$clone" worktree add -q --detach "$work/linked" HEAD
    for target in "$clone" "$work/linked"; do
        if "$init" --local-pre-push install "$target" > "$work/shared" 2>&1; then exit 1; fi
    done
    git -C "$clone" worktree remove "$work/linked"
    rmdir "$hooks"
    ln -s "$work/external" "$hooks"
    if "$init" --local-pre-push install "$clone" > "$work/link" 2>&1; then exit 1; fi
    test ! -e "$work/external/pre-push"
    if "$init" --local-pre-push install "$remote" > "$work/bare" 2>&1; then exit 1; fi
    if "$init" --local-pre-push install "$work/absent" > "$work/outside" 2>&1; then exit 1; fi
    if "$init" --local-pre-push install '' > "$work/empty" 2>&1; then exit 1; fi
    if GIT_DIR="$remote" "$init" --local-pre-push install "$clone" > "$work/git-dir" 2>&1; then exit 1; fi
    if "$init" --local-pre-push invalid "$clone" > "$work/bad" 2>&1; then exit 1; fi
    if "$init" --local-pre-push install "$clone" --force > "$work/extra" 2>&1; then exit 1; fi
)
