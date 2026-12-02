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
        if [ "$PROFILE" = "full" ]; then
            # shellcheck disable=SC2086
            render_engine "$agent" mcp $extra
        fi
    done
    IFS=$old_ifs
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
    old_ifs=$IFS
    IFS=','
    for agent in $AGENTS; do
        # shellcheck disable=SC2086
        render_engine "$agent" mantis $extra || warn "falha ao remover MANTIS de $agent"
        # shellcheck disable=SC2086
        render_engine "$agent" mcp $extra || warn "falha ao remover MCP de $agent"
    done
    IFS=$old_ifs
}
