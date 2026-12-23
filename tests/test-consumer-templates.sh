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
tools=${0%/*}
printf '%s\n' invoked >> "$tools/checks"
exit "$(cat "$tools/result")"
STUB
    chmod 755 "$work/mock/code-check"
    export PATH="$work/mock:$PATH"
    echo 0 > "$work/mock/result"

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
        echo "$failure" > "$work/mock/result"
        if git -C "$clone" push -q "$remote" HEAD:refs/heads/rejected > "$work/rejected" 2>&1; then exit 1; fi
        if git -C "$remote" show-ref --verify --quiet refs/heads/rejected; then exit 1; fi
    done
    test "$(grep -c '^invoked$' "$work/mock/checks")" = 3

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

    # Preserve the previous executable, including its mode, arguments and stdin.
    cat > "$installed" <<'PREVIOUS'
#!/bin/sh
set -eu
printf 'previous %s %s\n' "$1" "$2" >> "$CHECK_LOG"
test -z "${GITHUB_PAT-}" || exit 94
cat > "$CAPTURE"
exit "$PRIOR_STATUS"
PREVIOUS
    chmod 751 "$installed"
    cp -p "$installed" "$work/original"
    export CHECK_LOG="$work/mock/checks" CAPTURE="$work/stdin" PRIOR_STATUS=0
    echo 0 > "$work/mock/result"
    "$init" --local-pre-push plan "$clone"
    cmp "$work/original" "$installed"
    for action in install install status; do "$init" --local-pre-push "$action" "$clone"; done
    : > "$CHECK_LOG"
    git -C "$clone" push -q "$remote" HEAD:refs/heads/chained
    test "$(cat "$CHECK_LOG")" = "$(printf 'invoked\nprevious %s %s' "$remote" "$remote")"
    grep -F "refs/heads/chained" "$CAPTURE"
    : > "$CHECK_LOG"
    echo 2 > "$work/mock/result"
    if git -C "$clone" push -q "$remote" HEAD:refs/heads/deny; then exit 99; fi
    test "$(cat "$CHECK_LOG")" = invoked
    echo 0 > "$work/mock/result"
    original_ref=$(cat "$CAPTURE")
    if PRIOR_STATUS=32 git -C "$clone" push -q "$remote" HEAD:refs/heads/declined; then exit 99; fi
    if git -C "$remote" show-ref --verify --quiet refs/heads/declined; then exit 99; fi
    printf '%s\n%s\n' "$original_ref" "$original_ref" > "$work/records"
    rc=0
    (cd "$clone" && GITHUB_PAT=fixture PRIOR_STATUS=32 "$installed" origin "$remote" < "$work/records") || rc=$?
    test "$rc" = 32
    cmp "$work/records" "$CAPTURE"
    "$init" --local-pre-push remove "$clone"
    cmp "$work/original" "$installed"
    test "$(stat -c %a "$installed")" = 751
    rm "$installed"

    # Ambiguous, non-executable and indirect paths are never adopted.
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

# T07: push distinct commits while HEAD, index and working tree disagree.
# No GitHub, package installation, real credentials or network transport.
(
    unset GIT_DIR GIT_WORK_TREE GIT_INDEX_FILE GIT_COMMON_DIR GIT_CONFIG_COUNT
    unset GH_TOKEN GITHUB_TOKEN AGENT_CODE_TOOLKIT_PAT ANEETY_FRAMEY_PAT
    export GIT_CONFIG_NOSYSTEM=1 GIT_CONFIG_GLOBAL=/dev/null GIT_ALLOW_PROTOCOL=file
    export HOME="$work/push-home"
    fixture="$work/push with spaces"
    dest="$work/push-target.git"
    tools="$work/push-tools"
    mkdir "$HOME" "$tools"
    git init --template= -q -b main "$fixture"
    git init --template= --bare -q "$dest"
    cd "$fixture" || exit 1
    git config user.name Fixture
    git config user.email fixture@example.org
    git remote add origin "$dest"
    printf 'ls:\n  .txt: kebab-case\n' > .ls-lint.yml
    printf 'base\n' > revision.txt
    git add -- .ls-lint.yml revision.txt
    git commit -qm base
    base=$(git rev-parse HEAD)
    zeros=$(printf '%s' "$base" | tr '[:xdigit:]' 0)
    for name in alpha beta reject; do
        printf '%s\n' "$name" > revision.txt
        git add -- revision.txt
        commit=$(git commit-tree "$(git write-tree)" -p "$base" -m "$name")
        git update-ref "refs/heads/$name" "$commit"
    done
    alpha=$(git rev-parse refs/heads/alpha)
    beta=$(git rev-parse refs/heads/beta)
    git tag -a candidate -m candidate "$alpha"
    "$root/bin/mantis-init" --local-pre-push install "$fixture" > "$work/setup"
    printf 'staged\n' > revision.txt
    git add -- revision.txt
    before=$(git write-tree)
    printf 'local\n' > revision.txt
    printf 'private\n' > .env.local
    printf 'untracked\n' > untracked.txt
    cat > "$tools/code-check" <<'STUB'
#!/bin/sh
set -eu
tools=$(dirname -- "$0")
[ "$#" = 1 ] || exit 81
cd "$1" || exit 82
[ -f .ls-lint.yml ] && [ -f revision.txt ] || exit 83
value=$(cat revision.txt)
printf '%s\n' "$value" >> "$tools/events"
[ ! -e .env.local ] && [ ! -e untracked.txt ] || exit 84
[ -z "${GITHUB_PAT-}${GH_TOKEN-}${GITHUB_TOKEN-}${ANEETY_FRAMEY_PAT-}${AGENT_CODE_TOOLKIT_PAT-}" ] || exit 85
if [ "$value" = reject ]; then
    printf 'Traceback PRIVATE_FIXTURE\n' >&2
    exit "$(cat "$tools/reject-code")"
fi
STUB
    printf '1\n' > "$tools/reject-code"
    chmod 0755 "$tools/code-check"
    export PATH="$tools:$PATH"
    : > "$tools/events"
    # Both commits differ from the checked-out branch. Order is immaterial.
    GITHUB_PAT=synthetic GH_TOKEN=synthetic GITHUB_TOKEN=synthetic ANEETY_FRAMEY_PAT=synthetic AGENT_CODE_TOOLKIT_PAT=synthetic \
        git push -q origin refs/heads/alpha:refs/heads/one refs/heads/beta:refs/heads/two \
        > "$work/push" 2>&1 || {
            # Distinguish the actual checkout regression from a setup failure.
            if grep -Fxq local "$tools/events"; then exit 86; fi
            exit 92
        }
    test "$(LC_ALL=C sort "$tools/events")" = "$(printf 'alpha\nbeta')"
    test "$(git -C "$dest" rev-parse refs/heads/one)" = "$alpha"
    test "$(git -C "$dest" rev-parse refs/heads/two)" = "$beta"
    # Two different names for the same commit must run the validator only once.
    : > "$tools/events"
    printf '%s\n' "refs/heads/alpha $alpha refs/heads/a $zeros" "refs/heads/alpha $alpha refs/heads/b $zeros" |
        .git/hooks/pre-push origin "$dest"
    test "$(cat "$tools/events")" = alpha
    mkdir -p manifest
    printf '{"generated_by":"scripts/build-inventory.py","file_count":1,"files":[]}' > manifest/inventory.json
    git add manifest/inventory.json
    broken=$(git commit-tree "$(git write-tree)" -p "$base" -m broken)
    git restore --staged manifest/inventory.json
    if printf '%s\n' "HEAD $broken refs/heads/broken $zeros" | .git/hooks/pre-push origin "$dest" > "$work/invalid" 2>&1; then exit 98; fi

    : > "$tools/events"
    if git push -q origin refs/heads/alpha:refs/heads/accepted refs/heads/reject:refs/heads/rejected \
        > "$work/refused" 2>&1; then exit 87; fi
    grep -Fxq reject "$tools/events"
    if grep -Eq 'PRIVATE_FIXTURE|Traceback|synthetic' "$work/refused"; then exit 88; fi
    for branch in accepted rejected; do
        if git -C "$dest" show-ref --verify --quiet "refs/heads/$branch"; then exit 89; fi
    done

    # Feed malformed input directly, since Git will not generate it.
    for record in "refs/heads/alpha $alpha refs/heads/../bad $zeros" \
        "refs/heads/alpha invalid refs/heads/one $zeros" "refs/heads/alpha $alpha" \
        "(delete) $zeros refs/heads/../oops $beta" "(delete) $zeros refs/heads/two invalid"; do
        : > "$tools/events"
        if printf '%s\n' "$record" | .git/hooks/pre-push origin "$dest" > "$work/invalid" 2>&1; then exit 90; fi
        test ! -s "$tools/events"
        grep -Fq 'Próximo passo:' "$work/invalid"
    done

    # Parse the whole batch before invoking the checker. A tag may point at a blob.
    blob=$(git rev-parse "$alpha:revision.txt")
    : > "$tools/events"
    if printf '%s\n' "refs/heads/alpha $alpha refs/heads/ok $zeros" "bad line" |
        .git/hooks/pre-push origin "$dest" > "$work/batch" 2>&1; then exit 96; fi
    if printf '%s\n' "refs/tags/file $blob refs/tags/file $zeros" |
        .git/hooks/pre-push origin "$dest" > "$work/blob" 2>&1; then exit 97; fi
    test ! -s "$tools/events"

    for tag in annotated lightweight; do
        if [ "$tag" = annotated ]; then
            git tag -a "$tag" -m fixture refs/heads/reject
        else
            git tag "$tag" refs/heads/reject
        fi
        : > "$tools/events"
        if git push -q origin "refs/tags/$tag:refs/tags/$tag" > "$work/denied-tag" 2>&1; then exit 93; fi
        grep -Fxq reject "$tools/events"
        if git -C "$dest" show-ref --verify --quiet "refs/tags/$tag"; then exit 94; fi
    done
    : > "$tools/events"
    git push -q origin refs/tags/candidate:refs/tags/candidate
    test "$(cat "$tools/events")" = alpha
    test "$(git -C "$dest" rev-parse 'refs/tags/candidate^{commit}')" = "$alpha"
    for failure in 1 2; do
        printf '%s\n' "$failure" > "$tools/reject-code"
        : > "$tools/events"
        if git push -q --force-with-lease="refs/heads/one:$alpha" origin \
            refs/heads/reject:refs/heads/one > "$work/denied-rewrite" 2>&1; then exit 95; fi
        grep -Fxq reject "$tools/events"
        test "$(git -C "$dest" rev-parse refs/heads/one)" = "$alpha"
    done
    : > "$tools/events"
    git push -q --force-with-lease="refs/heads/one:$alpha" origin refs/heads/beta:refs/heads/one
    test "$(cat "$tools/events")" = beta
    test "$(git -C "$dest" rev-parse refs/heads/one)" = "$beta"
    : > "$tools/events"
    git push -q origin :refs/heads/two
    test ! -s "$tools/events"
    if git -C "$dest" show-ref --verify --quiet refs/heads/two; then exit 91; fi
    test "$(git rev-parse HEAD)" = "$base"
    test "$(git write-tree)" = "$before"
    test "$(cat revision.txt)" = local
    test "$(cat .env.local)" = private
    test "$(cat untracked.txt)" = untracked
)
