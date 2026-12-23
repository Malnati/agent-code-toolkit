FROM agent-code-toolkit-lab:local
USER root
RUN apt-get update && apt-get install -y --no-install-recommends jq
ARG LAB_PROXY
RUN --mount=type=bind,source=source.tar,target=/tmp/source.tar \
    set -eu; unset CODEX_HOME; export HOME=/root; \
    mkdir -p /opt/check/current; cd /opt/check/current; \
    tar -xf /tmp/source.tar --no-same-owner; \
    if [ -n "$LAB_PROXY" ]; then \
      printf '%s' "$LAB_PROXY" | grep -Exq 'http://[0-9]+(\.[0-9]+){3}:8080'; \
      sed -i "s|env -i HOME=|env -i HTTPS_PROXY=$LAB_PROXY https_proxy=$LAB_PROXY UV_SYSTEM_CERTS=true NODE_EXTRA_CA_CERTS=/etc/ssl/certs/ca-certificates.crt HOME=|;s|-- env -i |-- env -i HTTPS_PROXY=$LAB_PROXY https_proxy=$LAB_PROXY UV_SYSTEM_CERTS=true NODE_EXTRA_CA_CERTS=/etc/ssl/certs/ca-certificates.crt |" install/lib/codex-vps.sh; \
      sed -i "s|env.update(UV_NO_PROGRESS=|env.update(HTTPS_PROXY='$LAB_PROXY', UV_SYSTEM_CERTS='true', UV_NO_PROGRESS=|" install/mcp_dependencies.py; \
      sed -i "s|env -i HOME=.*UV_PROJECT_ENVIRONMENT|env -i HTTPS_PROXY=$LAB_PROXY UV_SYSTEM_CERTS=true HOME=\"\$HOME\" PATH=\"\$tools:/usr/bin:/bin\" UV_PROJECT_ENVIRONMENT|" scripts/setup-python-mcp.sh; \
      python3 scripts/build-inventory.py; \
    fi; \
    sh tests/test-codex-vps-deployment.sh /opt/check
