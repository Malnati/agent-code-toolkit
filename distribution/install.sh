#!/bin/sh
# Official Linux installer. No Git, language runtime or Make required.
set -eu
unset GH_TOKEN GITHUB_TOKEN GITHUB_PAT AGENT_CODE_TOOLKIT_PAT
# Strip any project-specific PAT before invoking tools.
for pat_name in $(/usr/bin/awk 'BEGIN {for (k in ENVIRON) if (k ~ /^[a-zA-Z_][a-zA-Z0-9_]*_PAT$/) print k}'); do
    unset "$pat_name"
done
cd "$(dirname -- "$0")/.."
case "${1---build}" in
    --build|--prebuilt) mode=${1---build} ;;
    *) exit 2 ;;
esac
[ "$#" -le 1 ] || exit 2
if [ -z "${TOOLKIT_ENGINE-}" ]; then
    if command -v podman >/dev/null; then TOOLKIT_ENGINE=podman; else TOOLKIT_ENGINE=docker; fi
fi
case "$TOOLKIT_ENGINE" in
    podman) export PODMAN_USERNS="${PODMAN_USERNS:-keep-id:uid=1000,gid=1000}" ;;
    docker) ;;
    *) exit 2 ;;
esac
: "${TOOLKIT_WORKSPACE:?Informe um diretório absoluto de projetos}"
case "$TOOLKIT_WORKSPACE" in /*) ;; *) exit 2 ;; esac
TOOLKIT_WORKSPACE=$(CDPATH='' cd -- "$TOOLKIT_WORKSPACE" && pwd -P) || exit 2
[ "$TOOLKIT_WORKSPACE" != / ] && [ "$TOOLKIT_WORKSPACE" != "$HOME" ] || exit 2
export TOOLKIT_WORKSPACE
export TOOLKIT_IMAGE="${TOOLKIT_IMAGE:-localhost/agent-code-toolkit:local}"
DATABASE_DAY=$(date -u +%F)
export DATABASE_DAY
engine() { "$TOOLKIT_ENGINE" "$@"; }
compose() { engine compose --env-file /dev/null -p agent-code-toolkit -f compose.yaml "$@"; }
provider=yes
engine compose version >/dev/null 2>&1 || provider=no
if [ "$mode" = --prebuilt ]; then
    engine image inspect "$TOOLKIT_IMAGE" >/dev/null
elif [ "$provider" = yes ]; then
    compose build toolkit
else
    engine build --build-arg "DATABASE_DAY=$DATABASE_DAY" --target toolkit \
        -t "$TOOLKIT_IMAGE" -f distribution/Containerfile .
fi
if [ "$provider" = yes ]; then
    compose up -d --no-build toolkit
    compose exec -T toolkit toolkit-doctor
else
    # Standalone engines without a Compose provider. Do not replace an
    # existing instance or mount the engine socket.
    engine run -d --name agent-code-toolkit --init --cap-drop=ALL \
        --security-opt=no-new-privileges --user 1000:1000 \
        --mount "type=bind,src=$TOOLKIT_WORKSPACE,dst=/srv/workspaces" "$TOOLKIT_IMAGE"
    engine exec agent-code-toolkit toolkit-doctor
fi
