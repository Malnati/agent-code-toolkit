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
