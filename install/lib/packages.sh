#!/bin/sh
# Copia os pacotes vendorizados e os executaveis para o prefixo de instalacao.
# Nao executar diretamente.

TOOLKIT_PACKAGES="similarity-python similarity-typescript mantis-guard agent-rules config-base deploy-sec-mcp py-deploy-sec-mcp ts-deploy-sec-mcp mcp-python-security"
TOOLKIT_BINS="analyze-similarity ast-similarity ts-ast-similarity mantis-init mantis-guard code-check toolkit-doctor"

install_packages() {
    safe_prefix_check
    for pkg in $TOOLKIT_PACKAGES; do
        src="$REPO_ROOT/packages/$pkg"
        dest="$TOOLKIT_LIB/$pkg"
        require_dir "$src" "restaure o repositorio agent-code-toolkit e reexecute o instalador"
        if [ "$DRY_RUN" -eq 1 ]; then
            log "[dry-run] copiar packages/$pkg -> $dest"
            continue
        fi
        rm -rf "$dest"
        mkdir -p "$dest"
        copy_tree "$src" "$dest"
        log "instalado: $dest"
    done
}

install_bins() {
    run_or_dry mkdir -p "$PREFIX/bin"
    for bin in $TOOLKIT_BINS; do
        src="$REPO_ROOT/bin/$bin"
        require_file "$src" "restaure bin/$bin no repositorio e reexecute o instalador"
        if [ "$DRY_RUN" -eq 1 ]; then
            log "[dry-run] instalar $PREFIX/bin/$bin"
            continue
        fi
        cp "$src" "$PREFIX/bin/$bin"
        chmod 0755 "$PREFIX/bin/$bin"
        log "instalado: $PREFIX/bin/$bin"
    done
}

install_share() {
    run_or_dry mkdir -p "$TOOLKIT_SHARE" "$TOOLKIT_STATE"
    for item in README.md LICENSE THIRD_PARTY_NOTICES.md manifest install scripts; do
        src="$REPO_ROOT/$item"
        [ -e "$src" ] || continue
        if [ "$DRY_RUN" -eq 1 ]; then
            log "[dry-run] copiar $item -> $TOOLKIT_SHARE/$item"
            continue
        fi
        rm -rf "${TOOLKIT_SHARE:?}/$item"
        cp -R "$src" "$TOOLKIT_SHARE/$item"
    done
    if [ "$DRY_RUN" -eq 0 ]; then
        find "$TOOLKIT_SHARE" -name '__pycache__' -type d -prune -exec rm -rf {} + 2>/dev/null || true
        log "instalado: $TOOLKIT_SHARE"
    fi
}

remove_packages() {
    safe_prefix_check
    if [ "$DRY_RUN" -eq 1 ]; then
        log "[dry-run] remover $TOOLKIT_LIB"
        return 0
    fi
    rm -rf "$TOOLKIT_LIB"
    log "removido: $TOOLKIT_LIB"
}

remove_bins() {
    for bin in $TOOLKIT_BINS; do
        if [ "$DRY_RUN" -eq 1 ]; then
            log "[dry-run] remover $PREFIX/bin/$bin"
            continue
        fi
        rm -f "$PREFIX/bin/$bin"
    done
    log "removido: binarios do toolkit em $PREFIX/bin"
}
