FROM ubuntu:24.04
RUN apt-get update && apt-get install -y --no-install-recommends bubblewrap ca-certificates git python3
ARG CODEX_SHA
RUN --mount=type=bind,source=.tmp/codex.tgz,target=/tmp/codex.tgz \
    echo "$CODEX_SHA  /tmp/codex.tgz" | sha256sum -c - && \
    mkdir /opt/codex && tar -xzf /tmp/codex.tgz -C /opt/codex --no-same-owner && \
    chmod -R a+rX /opt/codex && \
    usermod -l dev -d /home/dev -m ubuntu && groupmod -n dev ubuntu && \
    install -d -o dev -g dev /srv/workspaces /home/dev/.codex
COPY --chmod=644 .tmp/proxy.crt /usr/local/share/ca-certificates/lab.crt
RUN if test -s /usr/local/share/ca-certificates/lab.crt; then update-ca-certificates; fi
COPY --chmod=644 probe.py /opt/probe.py
ENV HOME=/home/dev CODEX_HOME=/home/dev/.codex PATH=/opt/codex/bin:$PATH
USER dev
WORKDIR /srv/workspaces
CMD ["python3", "-B", "/opt/probe.py"]
