#!/bin/sh
# Run only in the image builder, as the dedicated non-root account.
set -eu
prefix="$HOME/.local/agent-code-toolkit"
case "$(uname -m)" in
    x86_64) plan=ca5b3a670df4a2d7b229b76961393b575776b0c1d648fe40ec4f69202a8ab9d6 ;;
    aarch64) plan=9a3e334c68bc37d3e9279c769def63812700efe9707492de6132da02c7b20edc ;;
    *) exit 2 ;;
esac
# The MCP installer starts curl and uv with a clean environment. Only forward
# the numeric, unauthenticated Cloud proxy during this build step.
if [ -f /usr/local/share/ca-certificates/build.crt ]; then
    printf '%s\n' "$HTTPS_PROXY" | grep -Eq '^http://[0-9]+(\.[0-9]+){3}:8080$'
    mv "$prefix/bin/uv" "$prefix/bin/uv-real"
    for command in curl uv; do
        case "$command" in
            curl) binary=/usr/bin/curl ;;
            uv) binary="$prefix/bin/uv-real" ;;
        esac
        printf '#!/bin/sh\nexport HTTPS_PROXY=%s UV_SYSTEM_CERTS=true\nexec "%s" "$@"\n' \
            "$HTTPS_PROXY" "$binary" > "$prefix/bin/$command"
        chmod 700 "$prefix/bin/$command"
    done
fi
# OS dependencies are already installed in the base. This is the official
# unprivileged deployment step, including plan, integrity and trust checks.
CODEX_VPS_DEPLOYMENT=codex-vps sh install/install.sh --codex-vps-user \
    install "$prefix" 0 "$plan" '' '' /srv/workspaces
if [ -L "$prefix/bin/uv-real" ]; then
    unlink "$prefix/bin/curl"
    mv -f "$prefix/bin/uv-real" "$prefix/bin/uv"
fi
lib="$prefix/lib/agent-code-toolkit"
for project in similarity-python mcp-python-security; do
    uv sync --locked --python /usr/bin/python3 --project "$lib/$project" --no-dev
done
cat >> "$HOME/.codex/config.toml" <<TOML

[mcp_servers.mcp-python-security]
command = "$lib/mcp-python-security/.venv/bin/mcp-python-security"

[mcp_servers.mcp-python-security.env]
ALLOWED_WORKSPACE_DIR = "/srv/workspaces"
PYTHON_SECURITY_TOOL_DIR = "$prefix/bin"
OFFLINE_CACHE_DIR = "$HOME/trivy-cache"
TOML
