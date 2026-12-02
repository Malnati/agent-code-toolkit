#!/bin/sh
# Instalacao pinada de ferramentas externas e integracao do ai-memory.
# Nao executar diretamente.

LS_LINT_PLATFORM_ASSET() {
    case "$(platform_id)" in
        darwin-arm64) printf 'ls-lint-darwin-arm64\n' ;;
        darwin-amd64) printf 'ls-lint-darwin-amd64\n' ;;
        linux-arm64) printf 'ls-lint-linux-arm64\n' ;;
        linux-amd64) printf 'ls-lint-linux-amd64\n' ;;
        *) printf '\n' ;;
    esac
}

LS_LINT_SHA() {
    case "$(platform_id)" in
        darwin-arm64) printf '%s\n' "$LS_LINT_SHA_DARWIN_ARM64" ;;
        darwin-amd64) printf '%s\n' "$LS_LINT_SHA_DARWIN_AMD64" ;;
        linux-arm64) printf '%s\n' "$LS_LINT_SHA_LINUX_ARM64" ;;
        linux-amd64) printf '%s\n' "$LS_LINT_SHA_LINUX_AMD64" ;;
        *) printf '\n' ;;
    esac
}

AST_GREP_TARGET() {
    case "$(platform_id)" in
        darwin-arm64) printf 'aarch64-apple-darwin\n' ;;
        darwin-amd64) printf 'x86_64-apple-darwin\n' ;;
        linux-arm64) printf 'aarch64-unknown-linux-gnu\n' ;;
        linux-amd64) printf 'x86_64-unknown-linux-gnu\n' ;;
        *) printf '\n' ;;
    esac
}

AST_GREP_SHA() {
    case "$(platform_id)" in
        darwin-arm64) printf '%s\n' "$AST_GREP_SHA_DARWIN_ARM64" ;;
        darwin-amd64) printf '%s\n' "$AST_GREP_SHA_DARWIN_AMD64" ;;
        linux-arm64) printf '%s\n' "$AST_GREP_SHA_LINUX_ARM64" ;;
        linux-amd64) printf '%s\n' "$AST_GREP_SHA_LINUX_AMD64" ;;
        *) printf '\n' ;;
    esac
}

install_ls_lint() {
    asset=$(LS_LINT_PLATFORM_ASSET)
    sha=$(LS_LINT_SHA)
    [ -n "$asset" ] || die "ls-lint sem asset para $(platform_id)" "use macOS arm64/amd64 ou Ubuntu amd64/arm64"
    if [ "$DRY_RUN" -eq 0 ] && need_cmd "$PREFIX/bin/ls-lint" &&
        "$PREFIX/bin/ls-lint" --version 2>/dev/null | grep -qx "ls-lint v$LS_LINT_VERSION\|$LS_LINT_VERSION"; then
        log "ls-lint $LS_LINT_VERSION ja instalado"
        return 0
    fi
    url="https://github.com/loeffel-io/ls-lint/releases/download/v$LS_LINT_VERSION/$asset"
    if [ "$DRY_RUN" -eq 1 ]; then
        log "[dry-run] baixar e verificar $url"
        return 0
    fi
    tmp="$PREFIX/share/agent-code-toolkit/downloads/$asset"
    download_verify "$url" "$tmp" "$sha"
    install -m 0755 "$tmp" "$PREFIX/bin/ls-lint"
    rm -f "$tmp"
    log "instalado: $PREFIX/bin/ls-lint"
}

install_ast_grep() {
    target=$(AST_GREP_TARGET)
    sha=$(AST_GREP_SHA)
    [ -n "$target" ] || die "ast-grep sem asset para $(platform_id)" "use macOS arm64/amd64 ou Ubuntu amd64/arm64"
    if [ "$DRY_RUN" -eq 0 ] && need_cmd "$PREFIX/bin/ast-grep" &&
        "$PREFIX/bin/ast-grep" --version 2>/dev/null | grep -q "$AST_GREP_VERSION"; then
        log "ast-grep $AST_GREP_VERSION ja instalado"
        return 0
    fi
    require_cmd unzip "instale unzip (brew install unzip ou apt-get install unzip)"
    url="https://github.com/ast-grep/ast-grep/releases/download/$AST_GREP_VERSION/app-$target.zip"
    if [ "$DRY_RUN" -eq 1 ]; then
        log "[dry-run] baixar e verificar $url"
        return 0
    fi
    archive="$PREFIX/share/agent-code-toolkit/downloads/ast-grep-$target.zip"
    download_verify "$url" "$archive" "$sha"
    work=$(mktemp -d "${TMPDIR:-/tmp}/ast-grep.XXXXXX")
    unzip -q "$archive" -d "$work"
    binary=$(find "$work" -type f -name ast-grep | head -n 1)
    if [ -z "$binary" ]; then
        rm -rf "$work" "$archive"
        die "binario ast-grep ausente no arquivo baixado" "reporte o checksum $sha e tente novamente"
    fi
    install -m 0755 "$binary" "$PREFIX/bin/ast-grep"
    ln -sf "$PREFIX/bin/ast-grep" "$PREFIX/bin/sg"
    rm -rf "$work" "$archive"
    log "instalado: $PREFIX/bin/ast-grep"
}

install_ts_deps() {
    package_dir="$TOOLKIT_LIB/similarity-typescript"
    [ -f "$package_dir/package.json" ] || return 0
    require_cmd npm "instale Node.js 22.18 ou superior com npm"
    if [ "$DRY_RUN" -eq 1 ]; then
        log "[dry-run] npm install --omit=dev em $package_dir"
        return 0
    fi
    (cd "$package_dir" && npm install --omit=dev --no-audit --no-fund >/dev/null)
    log "instalado: dependencias Node.js de similarity-typescript"
}

install_python_tools() {
    require_cmd uv "instale uv (https://docs.astral.sh/uv/) e reexecute o instalador"
    if [ "$DRY_RUN" -eq 1 ]; then
        log "[dry-run] uv tool install ruff==$RUFF_VERSION"
        log "[dry-run] uv tool install basedpyright==$BASEDPYRIGHT_VERSION"
        return 0
    fi
    for package in "ruff==$RUFF_VERSION" "basedpyright==$BASEDPYRIGHT_VERSION"; do
        UV_TOOL_BIN_DIR="$PREFIX/bin" UV_TOOL_DIR="$PREFIX/share/uv/tools" \
            uv tool install --force "$package" >/dev/null ||
            die "falha ao instalar $package" "verifique a rede e reexecute o instalador"
    done
    log "instalado: ruff $RUFF_VERSION e basedpyright $BASEDPYRIGHT_VERSION"
}

install_memory() {
    require_cmd uv "instale uv (https://docs.astral.sh/uv/) e reexecute o instalador"
    if [ "$DRY_RUN" -eq 1 ]; then
        log "[dry-run] uv tool install ai-memory==$AI_MEMORY_VERSION"
        return 0
    fi
    UV_TOOL_BIN_DIR="$PREFIX/bin" UV_TOOL_DIR="$PREFIX/share/uv/tools" \
        uv tool install --force "ai-memory==$AI_MEMORY_VERSION" >/dev/null ||
        die "falha ao instalar ai-memory $AI_MEMORY_VERSION" "verifique a rede e reexecute o instalador"
    log "instalado: ai-memory $AI_MEMORY_VERSION"
}

memory_hook_agent() {
    case "$1" in
        claude) printf 'claude-code\n' ;;
        codex) printf 'codex\n' ;;
        opencode) printf 'open-code\n' ;;
        cursor) printf 'cursor\n' ;;
        copilot) printf 'copilot-cli\n' ;;
        gemini) printf 'gemini-cli\n' ;;
    esac
}

memory_mcp_client() {
    case "$1" in
        claude) printf 'claude-code\n' ;;
        codex) printf 'codex\n' ;;
        opencode) printf 'open-code\n' ;;
        cursor) printf 'cursor\n' ;;
        copilot) printf 'copilot\n' ;;
        gemini) printf 'gemini-cli\n' ;;
    esac
}

wire_memory_agents() {
    [ "$WIRE_MEMORY_HOOKS" -eq 1 ] || return 0
    memory_bin="$PREFIX/bin/ai-memory"
    if [ "$DRY_RUN" -eq 0 ] && [ ! -x "$memory_bin" ]; then
        warn "ai-memory ausente em $memory_bin; hooks de memoria nao foram ligados"
        return 0
    fi
    server_url="http://127.0.0.1:$PORT"
    old_ifs=$IFS
    IFS=','
    for agent in $AGENTS; do
        hook_agent=$(memory_hook_agent "$agent")
        mcp_client=$(memory_mcp_client "$agent")
        if [ -z "$hook_agent" ]; then
            continue
        fi
        if [ "$DRY_RUN" -eq 1 ]; then
            log "[dry-run] ai-memory install-hooks --agent $hook_agent --apply"
            log "[dry-run] ai-memory install-mcp --client $mcp_client --apply"
            continue
        fi
        "$memory_bin" install-hooks --agent "$hook_agent" --apply --server-url "$server_url" >/dev/null ||
            warn "ai-memory install-hooks falhou para $agent"
        "$memory_bin" install-mcp --client "$mcp_client" --apply --server-url "$server_url" >/dev/null ||
            warn "ai-memory install-mcp falhou para $agent"
        if [ "$agent" = "gemini" ]; then
            "$memory_bin" install-hooks --agent antigravity-cli --apply --server-url "$server_url" >/dev/null ||
                warn "ai-memory install-hooks falhou para antigravity-cli"
        fi
        log "ai-memory: $agent configurado"
    done
    IFS=$old_ifs
}

install_profile_tools() {
    case "$PROFILE" in
        minimal)
            install_ls_lint
            install_ast_grep
            install_python_tools
            install_ts_deps
            ;;
        memory)
            install_ls_lint
            install_ast_grep
            install_python_tools
            install_ts_deps
            install_memory
            wire_memory_agents
            ;;
        full)
            install_ls_lint
            install_ast_grep
            install_python_tools
            install_ts_deps
            install_memory
            wire_memory_agents
            ;;
    esac
}
