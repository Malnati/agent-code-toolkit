FROM agent-code-toolkit-lab:installed
USER root
RUN apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends jq shellcheck
USER dev
ENV UV_SYSTEM_CERTS=true NODE_EXTRA_CA_CERTS=/etc/ssl/certs/ca-certificates.crt
RUN uv venv --python /usr/bin/python3 /home/dev/ci && uv pip install --python /home/dev/ci/bin/python mcp==1.26.0 pre-commit==4.5.1 detect-secrets==1.5.0
ENV PATH=/home/dev/ci/bin:$PATH
