#!/bin/sh
# Isolate real Git remotes, fake GitHub and fail on leaked credentials.
set -eu
unset GIT_DIR GIT_WORK_TREE GIT_INDEX_FILE GIT_COMMON_DIR
export GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_NOSYSTEM=1
root=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd -P)
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
cd "$work"
export PATH="$work/bin:$PATH" EVENTS="$work/events"
mkdir bin
for name in agent-code-toolkit framey framey-agents framey-backend framey-devops framey-qa framey-sspa framey-website; do
    owner=Aneety
    if [ "$name" = agent-code-toolkit ]; then owner=Malnati; fi
    git init -q --template= "$name"
    git -C "$name" remote add origin "https://github.com/$owner/$name.git"
    git -C "$name" -c user.email=a@example.org -c user.name=A commit -qm init --allow-empty
done
mkdir agent-code-toolkit/lab
cp "$root/lab/setup-codex-cloud.sh" agent-code-toolkit/lab/
cat > bin/curl <<'MOCK'
#!/bin/sh
set -eu
test -z "${GITHUB_PAT-}${GH_TOKEN-}${GITHUB_TOKEN-}${AGENT_CODE_TOOLKIT_PAT-}${ANEETY_FRAMEY_PAT-}"
case "$*" in *fixture*) exit 10 ;; esac
for url do :; done
case "$url" in
    https://api.github.com/repos/Malnati/agent-code-toolkit/git/ref/heads/main) expected=fixtureToolkit ;;
    https://api.github.com/repos/Aneety/framey*/git/ref/heads/main) expected=fixtureFramey ;;
    *) exit 11 ;;
esac
test "$(cat)" = "Authorization: Bearer $expected"
printf '%s\n' "$url" >> "$EVENTS"
printf '%s' "${RESPONSE-200 }"
MOCK
chmod +x bin/curl
mkdir agent-code-toolkit/install
cat > agent-code-toolkit/install/install.sh <<'MOCK'
#!/bin/sh
set -eu
test -z "${GITHUB_PAT-}${GH_TOKEN-}${GITHUB_TOKEN-}${AGENT_CODE_TOOLKIT_PAT-}${ANEETY_FRAMEY_PAT-}"
test "$CODEX_HOME" = "$HOME/.codex"
test "$HOME" = "${EVENTS%/*}/.agent-code-toolkit-cloud/home"
echo "$1" >> "$EVENTS.steps"
if [ "${FAIL-}" = "$1" ]; then exit 12; fi
MOCK
cp agent-code-toolkit/install/install.sh bin/uv
chmod +x bin/uv
export AGENT_CODE_TOOLKIT_PAT=fixtureToolkit ANEETY_FRAMEY_PAT=fixtureFramey
export GITHUB_PAT=fixtureLegacy GH_TOKEN=fixtureOther GITHUB_TOKEN=fixtureOther
unset RESPONSE
check() {
    : > "$EVENTS"
    rc=0
    : > "$EVENTS.steps"
    sh agent-code-toolkit/lab/setup-codex-cloud.sh ${3---check} >result 2>&1 || rc=$?
    if grep -q fixture result; then exit 1; fi
    test "$rc" = "$1" && test "$(sort -u "$EVENTS" | wc -l)" = "$2" || {
        cat result >&2
        exit 1
    }
}
check 0 8
test ! -s "$EVENTS.steps"
check 0 8 ''
test "$(paste -sd, "$EVENTS.steps")" = check,install,venv,pip,sync,doctor
FAIL=install check 12 8 ''
test "$(paste -sd, "$EVENTS.steps")" = check,install
FAIL=sync check 12 8 ''
test "$(paste -sd, "$EVENTS.steps")" = check,install,venv,pip,sync
RESPONSE='200 app' check 0 8
grep -q OAuth result
AGENT_CODE_TOOLKIT_PAT='' check 2 0
ANEETY_FRAMEY_PAT='' check 2 0
ANEETY_FRAMEY_PAT='bad
header' check 2 0
RESPONSE='401 ' check 1 1
RESPONSE='302 ' check 1 1
git -C framey remote set-url --push origin https://github.com/Aneety/other.git
check 2 0
git -C framey config --unset remote.origin.pushurl
git -C framey remote set-url origin https://github.com/Malnati/framey.git
check 2 0
mv framey missing
check 2 0
