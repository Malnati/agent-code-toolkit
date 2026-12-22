#!/bin/sh
# Real Git objects and test doubles for package managers.
set -eu
umask 077
root=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd -P)
work=$(mktemp -d)
finish() {
    rc=$?
    rm -rf -- "${work:?}"
    if [ "$rc" = 0 ]; then
        printf '%s\n' '[LOG] Testes de pacotes concluídos. Próximo passo: valide o candidato com os gerenciadores reais.'
    else
        printf '[ERRO] Teste de pacotes falhou (%s). Próximo passo: confira a fixture em tests/test-packages.sh.\n' "$rc" >&2
    fi
    exit "$rc"
}
trap finish EXIT
cases() (
    unset GH_TOKEN GITHUB_TOKEN AGENT_CODE_TOOLKIT_PAT ANEETY_FRAMEY_PAT
    unset GIT_DIR GIT_INDEX_FILE GIT_WORK_TREE GIT_COMMON_DIR GIT_CONFIG_COUNT SKIP
    export GIT_CONFIG_NOSYSTEM=1 GIT_CONFIG_GLOBAL=/dev/null GIT_ALLOW_PROTOCOL=file
    export HOME="$work" PRE_COMMIT_HOME="$work/cache"
    repo="$work/clone with spaces"
    git init -q --template= "$repo"
    cd "$repo" || exit 2
    git config user.name Fixture
    git config user.email fixture@example.org
    mkdir scripts "$work/bin"
    gate=scripts/check-candidate.sh
    if [ -f "$root/$gate" ]; then cp "$root/$gate" "$gate"; fi
    cp "$root/scripts/export-candidate.sh" scripts/
    cp "$root/.pre-commit-config.yaml" .
    for name in ts-deploy-sec-mcp similarity-typescript similarity-python; do
        dir="packages/$name"
        mkdir -p "$dir"
        printf 'committed\n' > "$dir/source"
        case "$name" in
            similarity-python) touch "$dir/uv.lock" "$dir/pyproject.toml" ;;
            *) touch "$dir/package.json" "$dir/package-lock.json" ;;
        esac
    done
    mkdir install
    cat > install/install.sh <<'STUB'
#!/bin/sh
set -eu
[ -z "${GH_TOKEN-}${GITHUB_TOKEN-}${AGENT_CODE_TOOLKIT_PAT-}${ANEETY_FRAMEY_PAT-}" ]
[ -d "$HOME" ] && [ -d "$TMPDIR" ] || exit 64
case "$*" in
    "check --profile minimal") stage=check ;;
    "install --profile minimal --dry-run --yes --prefix $TMPDIR/prefix") stage=plan ;;
    "--prefix $TMPDIR/unused-prefix") stage=inventory ;;
    "install --profile full --agents codex --prefix $TMPDIR/toolkit-prefix --yes")
        mkdir -p "$TMPDIR/toolkit-prefix/bin"
        stage=install ;;
    *) exit 65 ;;
esac
tools=${PATH%%:*}
printf 'PRIVATE_FIXTURE\n' >&2
echo "$stage" >> "$tools/events"
if [ "$stage" = "$(cat "$tools/scenario")" ]; then exit 67; fi
STUB
    cp install/install.sh install/verify.sh
    cat > "$work/bin/python3" <<'STUB'
#!/bin/sh
set -eu
if [ "$1" != install/verify.py ]; then exec /usr/bin/python3 "$@"; fi
[ "$2" = --prefix ] && [ "$3" = "$TMPDIR/toolkit-prefix" ] && [ -d "$3/bin" ] || exit 66
tools=$(dirname -- "$0")
echo verify >> "$tools/events"
if [ "$(cat "$tools/scenario")" = verify ]; then exit 67; fi
STUB
    chmod 0755 "$work/bin/python3"
    mkdir -p .github/scripts tests
    cat > .github/scripts/lint-shell.sh <<'STUB'
#!/bin/sh
set -eu
tools=${PATH%%:*}
[ -z "${GH_TOKEN-}${GITHUB_TOKEN-}${AGENT_CODE_TOOLKIT_PAT-}${ANEETY_FRAMEY_PAT-}" ]
[ ! -e .env ] && [ ! -e .git ] && [ ! -e packages/similarity-python/private.txt ] || exit 62
for package in packages/*; do [ "$(cat "$package/source")" = committed ]; done
case "$0" in
    .github/scripts/lint-shell.sh)
        git ls-files --error-unmatch tests/run.sh >/dev/null
        stage=lint ;;
    tests/run.sh)
        [ -z "${GIT_DIR-}${GIT_WORK_TREE-}${GIT_INDEX_FILE-}" ]
        [ "$RUN_SIMILARITY" = 1 ] && [ "$TOOLKIT_GIT_INTEGRATION" = 1 ] || exit 63
        stage=suite ;;
    *) exit 64 ;;
esac
echo "$stage" >> "$tools/events"
echo 'PRIVATE_FIXTURE'
echo 'Traceback PRIVATE_FIXTURE' >&2
scenario=$(cat "$tools/scenario")
if [ "$stage" = "$scenario" ]; then
    echo '[ERRO] Grupos de teste com falha: pacotes(73) PrivateToken(7). Próximo passo: confira as fixtures.' >&2
    exit 67
fi
if [ "$stage" = suite ]; then
    case "$scenario" in
        empty) exit 0 ;;
        malformed) echo '[LOG] 0 grupos de teste concluídos.' ;;
        *) echo '[LOG] 20 grupos de teste concluídos. Próximo passo: confira o inventário.' ;;
    esac
fi
STUB
    cp .github/scripts/lint-shell.sh tests/run.sh
    git add -- .pre-commit-config.yaml scripts packages install .github/scripts tests
    git commit -qm base
    commit=$(git rev-parse HEAD)
    cat > "$work/bin/npm" <<'STUB'
#!/bin/sh
set -eu
tools=$(dirname -- "$0")
[ -z "${GH_TOKEN-}${GITHUB_TOKEN-}${AGENT_CODE_TOOLKIT_PAT-}${ANEETY_FRAMEY_PAT-}${NODE_OPTIONS-}${NPM_TOKEN-}" ]
[ ! -e .env ] && [ ! -e .git ] && [ ! -e packages/similarity-python/private.txt ] || exit 62
for package in packages/*; do [ "$(cat "$package/source")" = committed ]; done
case "$*" in
    "ci --prefix packages/ts-deploy-sec-mcp --ignore-scripts --no-audit --no-fund") stage=gate-ci ;;
    "run typecheck --prefix packages/ts-deploy-sec-mcp") stage=gate-types ;;
    "test --prefix packages/ts-deploy-sec-mcp") stage=gate-test ;;
    "run --locked --project packages/similarity-python python -m unittest discover -s packages/similarity-python/tests") stage=python ;;
    "ci --prefix packages/similarity-typescript --ignore-scripts --no-audit --no-fund") stage=ts-ci ;;
    "test --prefix packages/similarity-typescript") stage=ts-test ;;
    "run typecheck --prefix packages/similarity-typescript") stage=ts-types ;;
    *) exit 63 ;;
esac
echo "$stage" >> "$tools/events"
echo 'PRIVATE_FIXTURE'
echo 'Traceback PRIVATE_FIXTURE' >&2
if [ "$stage" = "$(cat "$tools/scenario")" ]; then exit 67; fi
STUB
    chmod 0755 "$work/bin/npm"
    cp "$work/bin/npm" "$work/bin/uv"
    export PATH="$work/bin:$PATH" TOOLKIT_EXPECT_COMMIT="$commit"
    printf 'success\n' > "$work/bin/scenario"
    if [ "${TOOLKIT_GIT_INTEGRATION:-0}" = 1 ]; then
        pre-commit run toolkit-suite --hook-stage manual --all-files || exit 73
        pre-commit run toolkit-packages --hook-stage manual --all-files || exit 71
        pre-commit run toolkit-installation --hook-stage manual --all-files || exit 72
    fi
    printf 'staged\n' > packages/similarity-python/source
    git add -- packages/similarity-python/source
    printf 'local\n' > packages/similarity-typescript/source
    touch packages/similarity-python/private.txt .env
    before=$(git write-tree)
    for mode in --packages --installation --suite; do
        extra=
        case "$mode" in
            --packages) sequence='gate-ci gate-types gate-test python ts-ci ts-test ts-types' ;;
            --suite) sequence='lint suite'; extra='empty malformed' ;;
            --installation) sequence='check plan inventory install verify' ;;
        esac
        for scenario in success $sequence $extra different absent short; do
            printf '%s\n' "$scenario" > "$work/bin/scenario"
            : > "$work/bin/events"
            expected=$commit
            case "$scenario" in
                different) expected=$before ;;
                absent) expected='' ;;
                short) expected=$(printf '%.10s' "$commit") ;;
            esac
            rc=0
            GH_TOKEN=synthetic GITHUB_TOKEN=synthetic AGENT_CODE_TOOLKIT_PAT=synthetic ANEETY_FRAMEY_PAT=synthetic \
                NODE_OPTIONS=synthetic NPM_TOKEN=synthetic TOOLKIT_EXPECT_COMMIT="$expected" \
                sh "$gate" "$mode" > "$work/log" 2>&1 || rc=$?
            events=$(paste -sd ' ' "$work/bin/events")
            case "$scenario" in
                success)
                    [ "$rc" = 0 ] && [ "$events" = "$sequence" ] || exit 81
                    if [ "$mode" = --suite ]; then grep -Fq '20 grupos de teste concluídos' "$work/log"; fi
                    grep -q "$commit" "$work/log" ;;
                empty|malformed) [ "$rc" = 2 ] && [ "$events" = "$sequence" ] || exit 84 ;;
                different|absent|short) [ "$rc" = 2 ] && [ -z "$events" ] || exit 82 ;;
                *) [ "$rc" = 67 ] && [ "$events" = "${sequence%%"$scenario"*}$scenario" ] || exit 83 ;;
            esac
            if [ "$scenario" = suite ]; then grep -Fq 'pacotes(73)' "$work/log"; fi
            test "$(wc -l < "$work/log")" -eq 1
            grep -Eq '^\[(LOG|ERRO)\] .+Próximo passo: ' "$work/log"
            if grep -Eq 'Traceback|PRIVATE_FIXTURE|synthetic|PrivateToken' "$work/log"; then exit 85; fi
            test "$(git write-tree)" = "$before"
            test "$(cat packages/similarity-typescript/source)" = local
        done
    done
)
cases >/dev/null 2>&1
