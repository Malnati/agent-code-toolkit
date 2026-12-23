#!/bin/sh
set -eu
unset GH_TOKEN GITHUB_TOKEN GITHUB_PAT AGENT_CODE_TOOLKIT_PAT ANEETY_FRAMEY_PAT
cd "$(dirname -- "$0")/.."
state="$(cd .. && pwd -P)/.agent-code-toolkit-cloud"
export PATH="$state/ci/bin:$state/prefix/bin:$PATH"
export HOME="$state/home" CODEX_HOME="$state/home/.codex" UV_SYSTEM_CERTS=true
export NODE_EXTRA_CA_CERTS="${NODE_EXTRA_CA_CERTS:-/etc/ssl/certs/ca-certificates.crt}"
test -x "$state/ci/bin/shellcheck" && test -x "$state/prefix/bin/ast-grep" || {
    printf '%s\n' '[ERRO] Instalação ausente. Próximo passo: execute make cloud-setup.' >&2
    exit 2
}
sh install/verify.sh --prefix "$state/prefix"
sh .github/scripts/lint-shell.sh
sh tests/test-cloud-setup.sh
RUN_SIMILARITY=1 TOOLKIT_GIT_INTEGRATION=1 sh tests/run.sh
python3 -B -m unittest discover -s lab
node --test lab/external.test.mjs
