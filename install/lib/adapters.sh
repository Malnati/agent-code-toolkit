#!/bin/sh
# Renderizacao de configuracao nos seis motores. Nao executar diretamente.

render_engine() {
    engine=$1
    mode=$2
    shift 2
    python3 -B "$REPO_ROOT/install/render_config.py" \
        --engine "$engine" \
        --mode "$mode" \
        --prefix "$PREFIX" \
        --home "$HOME" \
        "$@"
}

manage_structural_mcp() {
    action=$1
    shift
    modern=$(printf '%s\n' "$AGENTS" | tr ',' '\n' | awk '$0 != "gemini"' | paste -sd ',' -)
    [ -n "$modern" ] || return 0
    python3 -B "$REPO_ROOT/install/mcp_install.py" "$action" --scope user \
        --repo "$REPO_ROOT" --prefix "$PREFIX" --agents "$modern" \
        --servers ast-grep,serena "$@"
}

render_all() {
    if [ ! -f "$REPO_ROOT/install/render_config.py" ]; then
        die "render_config.py ausente" "restaure install/render_config.py e reexecute o instalador"
    fi
    extra=""
    if [ "$DRY_RUN" -eq 1 ]; then
        extra="--dry-run"
    fi
    old_ifs=$IFS
    IFS=','
    for agent in $AGENTS; do
        # shellcheck disable=SC2086
        render_engine "$agent" mantis $extra
        if [ "$PROFILE" = "full" ] && [ "$agent" = gemini ]; then
            # shellcheck disable=SC2086
            render_engine "$agent" mcp $extra
        fi
    done
    IFS=$old_ifs
    if [ "$PROFILE" = "full" ]; then
        if [ -n "${CODEX_ORCA_MCP_APPROVAL:-}" ]; then
            if [ "$DRY_RUN" -eq 1 ]; then
                manage_structural_mcp install --repo "$HOME" --dry-run --json
            else
                manage_structural_mcp install --repo "$HOME" --yes --approve-deps "$CODEX_ORCA_MCP_APPROVAL"
            fi
        else
            # shellcheck disable=SC2086
            manage_structural_mcp install --yes $extra
        fi
    fi
}

uninstall_all() {
    if [ ! -f "$REPO_ROOT/install/render_config.py" ]; then
        warn "render_config.py ausente; pulando limpeza de configuracao"
        return 0
    fi
    extra="--uninstall"
    if [ "$DRY_RUN" -eq 1 ]; then
        extra="$extra --dry-run"
    fi
    if [ "$DRY_RUN" -eq 1 ]; then
        manage_structural_mcp uninstall --dry-run
    else
        manage_structural_mcp uninstall --yes
        if [ -d "$TOOLKIT_STATE/mcp" ] && [ -n "$(find "$TOOLKIT_STATE/mcp" -maxdepth 1 -type f -name '*.json' -print)" ]; then
            die "ainda existem registros vinculados ao prefixo" "remova-os com mcp uninstall antes de remover o toolkit"
        fi
    fi
    old_ifs=$IFS
    IFS=','
    for agent in $AGENTS; do
        # shellcheck disable=SC2086
        render_engine "$agent" mantis $extra || warn "falha ao remover MANTIS de $agent"
        # shellcheck disable=SC2086
        if [ "$agent" = gemini ]; then
            render_engine "$agent" mcp $extra || warn "falha ao remover MCP legado de $agent"
        fi
    done
    IFS=$old_ifs
}
