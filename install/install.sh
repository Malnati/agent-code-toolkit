#!/bin/sh
# Instalador portavel do agent-code-toolkit (macOS e Ubuntu).
#
# Uso:
#   install/install.sh check     [--profile minimal|full] [--agents ...]
#   install/install.sh install   [--prefix ~/.local] [--profile ...] [--dry-run] [--yes]
#   install/install.sh doctor    [--prefix ~/.local]
#   install/install.sh upgrade   [--prefix ~/.local]
#   install/install.sh uninstall [--prefix ~/.local] [--agents ...]
#
# Sem sudo. O prefixo padrao e ~/.local e nunca sobrescreve dado de runtime do
# sessoes, bancos, logs, caches ou segredos.
set -eu

SCRIPT_DIR=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd)
REPO_ROOT=$(CDPATH='' cd -- "$SCRIPT_DIR/.." && pwd)
export REPO_ROOT

# The MCP-only path never installs toolchains or touches hooks.
if [ "${1-}" = "mcp" ]; then
    shift
    exec python3 -B "$SCRIPT_DIR/mcp_install.py" "$@"
fi

for option do
    case "$option" in
        --deployment | --codex-vps-user)
            . "$SCRIPT_DIR/lib/common.sh"
            . "$SCRIPT_DIR/pins.sh"
            . "$SCRIPT_DIR/lib/codex-vps.sh"
            if [ "${1-}" = --codex-vps-user ]; then
                shift
                codex_vps_as_user "$@"
            else
                codex_vps "$@"
            fi
            exit
            ;;
    esac
done

# Keep child output (including dependency- and hook-controlled output) off
# the terminal. The child retains its normal exit status and errexit behavior.
if [ "${1-}" != "--toolkit-internal" ]; then
    picked=${1:-install}
    confirmed=0
    simulate=0
    for argument do
        case "$argument" in
            -h | --help) picked=help ;;
            --yes | -y) confirmed=1 ;;
            --dry-run) simulate=1 ;;
        esac
    done
    case "$picked" in
        help) exec sh "$0" --toolkit-internal help ;;
        install | upgrade | uninstall)
            if [ "$confirmed" -eq 0 ] && [ "$simulate" -eq 0 ]; then
                printf '%s\n' '[AVISO] Nenhum arquivo foi alterado. Próximo passo: revise com --dry-run ou aplique com --yes.' >&2
                exit 2
            fi ;;
        check | doctor) ;;
        *) printf '%s\n' '[ERRO] Comando inválido. Próximo passo: consulte --help.' >&2; exit 2 ;;
    esac
    report=$(mktemp)
    trap 'rm -f -- "$report"' EXIT
    status=0
    TOOLKIT_INSTALL_REPORT="$report" sh "$0" --toolkit-internal "$@" >/dev/null 2>&1 || status=$?
    if [ -s "$report" ]; then
        cat "$report" >&2
    fi
    if [ "$status" -eq 0 ]; then
        case "$picked:$simulate" in
            *:1) next='revise a seleção e aplique com --yes' ;;
            install:* | upgrade:*) next='reinicie o agente e rode doctor' ;;
            check:*) next='revise o alvo com install --dry-run' ;;
            uninstall:*) next='reinicie os agentes afetados' ;;
            *) next='nenhuma ação adicional necessária' ;;
        esac
        printf '[LOG] %s concluído. Próximo passo: %s.\n' "$picked" "$next"
        exit 0
    else
        printf '[ERRO] %s não concluído (código %s). Próximo passo: consulte --help, confira pré-requisitos e repita com --dry-run.\n' "$picked" "$status" >&2
        exit "$status"
    fi
fi
shift

# shellcheck source=install/lib/common.sh
. "$REPO_ROOT/install/lib/common.sh"
# shellcheck source=install/pins.sh
. "$REPO_ROOT/install/pins.sh"
# shellcheck source=install/lib/packages.sh
. "$REPO_ROOT/install/lib/packages.sh"
# shellcheck source=install/lib/tools.sh
. "$REPO_ROOT/install/lib/tools.sh"
# shellcheck source=install/lib/adapters.sh
. "$REPO_ROOT/install/lib/adapters.sh"

usage() {
    cat <<'EOF'
agent-code-toolkit — instalador portavel (macOS / Ubuntu)

Uso:
  install/install.sh <comando> [opcoes]

Comandos:
  check       Verifica prerequisitos e mostra o plano, sem alterar nada.
  install     Instala pacotes, ferramentas pinadas, MANTIS e MCPs publicos opcionais.
  doctor      Confere hashes, drift de origem e configuracao.
  upgrade     Reaplica pacotes e configuracao sobre uma instalacao existente.
  uninstall   Remove apenas arquivos e configuracoes gerenciados pelo toolkit.
  mcp         Inventaria e registra servidores MCP sem instalar hooks.

Opcoes:
  --prefix DIR        Prefixo de instalacao (padrao: ~/.local). Sem sudo.
  --profile NOME      minimal (padrao) ou full.
  --agents LISTA      Lista CSV suportada: codex (padrao: codex).
  --deployment codex-vps|codex-vps-development --target-user USUARIO
                      Ubuntu headless com Codex e hooks restritos. Veja docs/install.md.
  --workspace-root DIR
                      Raiz absoluta dos checkouts para install e upgrade na VPS.
  --repo DIR [--template NOME]
                      Detecta o perfil MANTIS do checkout em install/upgrade.
  --approve-deps SHA  Aplica o plano de dependências MCP revisado.
  --dry-run           Mostra o que seria feito, sem escrever.
  --yes, -y           Nao pede confirmacao.
  -h, --help          Mostra esta ajuda.

Perfis:
  minimal   Similaridade Python/TS, MANTIS Python/TS, ls-lint, ast-grep, ruff, basedpyright.
  full      minimal + servidores MCP ast-grep e serena.

Próximo passo: revise a instalação com install --dry-run, ou consulte mcp --help.
EOF
}

cmd_check() {
    log "== agent-code-toolkit check =="
    log "sistema: $(detect_os) $(detect_arch)"
    log "prefixo: $PREFIX"
    log "perfil:  $PROFILE"
    log "agentes: $AGENTS"
    failures=0
    warnings=0

    if need_cmd python3; then
        py_version=$(python3 -c 'import sys; print(f"{sys.version_info.major}.{sys.version_info.minor}")')
        if version_ge "$py_version" "3.12"; then
            log "OK    python3 $py_version"
        else
            err "FALHA python3 $py_version (minimo 3.12)"
            failures=$((failures + 1))
        fi
    else
        err "FALHA python3 ausente (minimo 3.12)"
        failures=$((failures + 1))
    fi

    for tool in curl tar unzip; do
        if need_cmd "$tool"; then
            log "OK    $tool"
        else
            err "FALHA $tool ausente"
            failures=$((failures + 1))
        fi
    done

    if need_cmd node; then
        node_version=$(node --version | tr -d 'v')
        if version_ge "$node_version" "22.18"; then
            log "OK    node $node_version"
        else
            err "FALHA node $node_version (minimo 22.18)"
            failures=$((failures + 1))
        fi
    else
        err "FALHA node ausente (minimo 22.18)"
        failures=$((failures + 1))
    fi

    if need_cmd npm; then
        log "OK    npm $(npm --version)"
    else
        err "FALHA npm ausente"
        failures=$((failures + 1))
    fi

    if need_cmd uv; then
        log "OK    uv $(uv --version | awk '{print $2}')"
    else
        err "FALHA uv ausente (https://docs.astral.sh/uv/)"
        failures=$((failures + 1))
    fi

    if need_cmd ls-lint; then
        log "OK    ls-lint $(ls-lint --version 2>/dev/null || echo presente)"
    else
        warn "ls-lint sera baixado do release v$LS_LINT_VERSION"
        warnings=$((warnings + 1))
    fi

    if need_cmd ast-grep; then
        log "OK    ast-grep $(ast-grep --version 2>/dev/null | head -n 1)"
    else
        warn "ast-grep sera baixado do release $AST_GREP_VERSION"
        warnings=$((warnings + 1))
    fi


    if [ "$failures" -gt 0 ]; then
        log "check: FAIL ($failures prerequisito(s) ausente(s), $warnings aviso(s))"
        log "Proximo passo: instale os itens marcados como FALHA e reexecute check."
        return 1
    fi
    log "check: PASS ($warnings aviso(s))"
    log "Proximo passo: rode install/install.sh install --profile $PROFILE."
}

write_install_metadata() {
    [ "$DRY_RUN" -eq 1 ] && return 0
    mkdir -p "$TOOLKIT_STATE"
    cat >"$TOOLKIT_STATE/install.json" <<EOF
{
  "toolkit_version": "0.1.0",
  "profile": "$PROFILE",
  "agents": "$AGENTS",
  "prefix": "$PREFIX",
  "installed_at": "$(date -u +%Y-%m-%dT%H:%M:%SZ)"
}
EOF
}

cmd_install() {
    validate_profile
    validate_agents
    safe_prefix_check
    log "== agent-code-toolkit install =="
    log "prefixo: $PREFIX | perfil: $PROFILE | agentes: $AGENTS"
    if ! confirm "Aplicar instalacao em $PREFIX?"; then
        die "confirmacao explicita ausente" "revise com --dry-run ou aplique com --yes"
    fi
    if [ -n "$MANTIS_REPO" ]; then
        MANTIS_REPO=$(git -C "$MANTIS_REPO" rev-parse --show-toplevel) || die "Checkout Git inválido"
        "$REPO_ROOT/bin/mantis-init" "$MANTIS_REPO" --profile adapt-existing --template "${MANTIS_TEMPLATE:-auto}" --dry-run >>"${TOOLKIT_INSTALL_REPORT:-/dev/stdout}" 2>&1
    fi
    # Validate selected configurations before copying files or wiring memory.
    saved_dry_run=$DRY_RUN
    DRY_RUN=1
    render_all
    DRY_RUN=$saved_dry_run
    install_packages
    install_bins
    install_share
    install_profile_tools
    render_all
    write_install_metadata
    if [ "$DRY_RUN" -eq 1 ]; then
        log "install: DRY-RUN concluido; nada foi escrito."
        return 0
    fi
    if [ -n "$MANTIS_REPO" ]; then
        "$PREFIX/bin/mantis-init" "$MANTIS_REPO" --profile adapt-existing --template "${MANTIS_TEMPLATE:-auto}" >>"${TOOLKIT_INSTALL_REPORT:-/dev/stdout}" 2>&1
    fi
    python3 -B "$REPO_ROOT/install/verify.py" --prefix "$PREFIX"
    log "Proximo passo: reinicie o Codex para carregar hooks/MCP; rode install/install.sh doctor."
}

cmd_upgrade() {
    log "== agent-code-toolkit upgrade =="
    cmd_install
}

cmd_doctor() {
    validate_profile
    log "== agent-code-toolkit doctor =="
    log "prefixo: $PREFIX | perfil declarado: $PROFILE"
    python3 -B "$REPO_ROOT/install/verify.py" --prefix "$PREFIX"
    if [ -f "$TOOLKIT_STATE/install.json" ]; then
        log "metadata:"
        sed 's/^/  /' "$TOOLKIT_STATE/install.json"
    fi
    log "Proximo passo: se houver AVISO de drift, atualize o snapshot quando fizer sentido."
}

cmd_uninstall() {
    validate_agents
    safe_prefix_check
    log "== agent-code-toolkit uninstall =="
    log "prefixo: $PREFIX | agentes: $AGENTS"
    if ! confirm "Remover a instalacao em $PREFIX?"; then
        die "confirmacao explicita ausente" "revise com --dry-run ou aplique com --yes"
    fi
    uninstall_all
    remove_bins
    remove_packages
    if [ "$DRY_RUN" -eq 0 ]; then
        rm -rf "$TOOLKIT_SHARE"
        rmdir "$PREFIX/bin" "$PREFIX/lib" "$PREFIX/share" 2>/dev/null || true
    fi
    log "uninstall: concluido; ferramentas externas pinadas (ls-lint, ast-grep, ruff,"
    log "basedpyright) permanecem no prefixo para nao afetar outros usos."
}

main() {
    command=${1:-install}
    if [ "$#" -gt 0 ]; then
        shift
    fi
    parse_common_args "$@"
    PATH="$PREFIX/bin:$PATH"
    export PATH
    if [ "$INSTALL_SHOW_HELP" -eq 1 ]; then
        usage
        return 0
    fi
    case "$MANTIS_REPO:$MANTIS_TEMPLATE" in
        :) ;;
        :*) die "--template exige --repo" ;;
        *) case "$command" in install | upgrade) ;; *) die "--repo exige install ou upgrade" ;; esac ;;
    esac
    case "$command" in
        check) cmd_check ;;
        install) cmd_install ;;
        doctor) cmd_doctor ;;
        upgrade) cmd_upgrade ;;
        uninstall) cmd_uninstall ;;
        help | -h | --help) usage ;;
        *) die "comando desconhecido: $command" "use check, install, doctor, upgrade ou uninstall" ;;
    esac
}

main "$@"
