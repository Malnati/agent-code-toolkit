#!/bin/sh
# The Cloud session owns GitHub access and the conversation. The test service
# owns the installed CLI, restricted hooks and local MCP processes.
set -eu
unset GH_TOKEN GITHUB_TOKEN GITHUB_PAT AGENT_CODE_TOOLKIT_PAT
# Strip any project-specific PAT before invoking tools.
for pat_name in $(/usr/bin/awk 'BEGIN {for (k in ENVIRON) if (k ~ /^[a-zA-Z_][a-zA-Z0-9_]*_PAT$/) print k}'); do
    unset "$pat_name"
done
unset DOCKER_HOST DOCKER_CONTEXT DOCKER_TLS DOCKER_TLS_VERIFY DOCKER_CERT_PATH
cd "$(dirname -- "$0")/.."
export TOOLKIT_IMAGE=localhost/agent-code-toolkit:cloud
engine() { docker --host=unix:///var/run/docker.sock "$@"; }
compose() { engine compose --env-file /dev/null -p toolkit-cloud -f lab/compose.test.yaml "$@"; }

case "${1-}" in
    start)
        engine info --format '{{.ServerVersion}}' >/dev/null
        set -- --build-arg "DATABASE_DAY=$(date -u +%F)" --target toolkit \
            -f distribution/Containerfile -t "$TOOLKIT_IMAGE"
        if [ -n "${CODEX_PROXY_CERT-}" ]; then
            address=$(getent ahostsv4 proxy | awk 'NR==1 {print $1}')
            printf '%s\n' "$address" | grep -Eq '^[0-9]+(\.[0-9]+){3}$'
            proxy="http://$address:8080"
            set -- "$@" --secret "id=cloud_ca,src=$CODEX_PROXY_CERT" \
                --build-arg "http_proxy=$proxy" --build-arg "https_proxy=$proxy" \
                --build-arg "HTTP_PROXY=$proxy" --build-arg "HTTPS_PROXY=$proxy"
        fi
        engine build "$@" .
        compose up -d --no-build --pull never toolkit
        compose exec -T toolkit toolkit-doctor ;;
    test)
        compose exec -T toolkit sh lab/verify-runtime.sh
        compose exec -T toolkit node lab/control.mjs lab-validate ;;
    exec) compose exec -T toolkit node lab/control.mjs lab-exec ;;
    down) compose down ;;
    *) exit 2 ;;
esac
