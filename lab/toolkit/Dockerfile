FROM agent-code-toolkit-lab:local
USER root
ARG APPROVE_DEPS
ARG LAB_PROXY
RUN --mount=type=bind,source=source.tar,target=/tmp/source.tar \
    set -eu; mkdir /opt/source; cd /opt/source; \
    tar -xf /tmp/source.tar --no-same-owner; \
    if [ -n "$LAB_PROXY" ]; then \
      printf '%s' "$LAB_PROXY" | grep -Ex 'http://[0-9]+(\.[0-9]+){3}:8080'; \
      sed -i "s|-- env -i |-- env -i HTTPS_PROXY=$LAB_PROXY https_proxy=$LAB_PROXY UV_SYSTEM_CERTS=true NODE_EXTRA_CA_CERTS=/etc/ssl/certs/ca-certificates.crt |" install/lib/codex-vps.sh; \
      sed -i "s|env.update(UV_NO_PROGRESS=|env.update(HTTPS_PROXY='$LAB_PROXY', UV_SYSTEM_CERTS='true', UV_NO_PROGRESS=|" install/mcp_dependencies.py; \
      python3 scripts/build-inventory.py; \
    fi; \
    sh install/install.sh install --deployment codex-vps --target-user dev \
      --workspace-root /srv/workspaces --yes --approve-deps "$APPROVE_DEPS"
ENV PATH=/home/dev/.local/agent-code-toolkit/bin:$PATH
USER dev
