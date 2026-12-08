#!/bin/sh
# Utilitarios comuns do instalador (POSIX sh). Nao executar diretamente.

log() { printf '%s\n' "$*"; }
warn() { printf 'AVISO: %s\n' "$*" >&2; }
err() { printf 'ERRO: %s\n' "$*" >&2; }

die() {
    err "$1"
    if [ "$#" -gt 1 ]; then
        printf 'Proximo passo: %s\n' "$2" >&2
    fi
    exit 1
}

need_cmd() { command -v "$1" >/dev/null 2>&1; }

require_cmd() {
    need_cmd "$1" || die "comando obrigatorio ausente: $1" "$2"
}

detect_os() { uname -s | tr '[:upper:]' '[:lower:]'; }

configure_orca_systemd_path() {
    [ "$(detect_os)" = linux ] || return 0
    _orca_uid=$(id -u)
    [ "$_orca_uid" != 0 ] || return 0
    if [ "${1-}" != --provision ]; then
        [ -f "$HOME/.config/systemd/user/orca-serve.service" ] || return 0
    fi
    if [ -z "${XDG_RUNTIME_DIR:-}" ] && [ -d "/run/user/$_orca_uid" ]; then
        XDG_RUNTIME_DIR="/run/user/$_orca_uid"
        export XDG_RUNTIME_DIR
    fi
    python3 -B "$SCRIPT_DIR/codex-orca-service.py" "${deployment_prefix:-$PREFIX}" "$@"
}

detect_arch() {
    case "$(uname -m)" in
        arm64 | aarch64) printf 'arm64\n' ;;
        x86_64 | amd64) printf 'amd64\n' ;;
        *) uname -m ;;
    esac
}

platform_id() { printf '%s-%s\n' "$(detect_os)" "$(detect_arch)"; }

sha256_file() {
    if need_cmd sha256sum; then
        sha256sum "$1" | awk '{print $1}'
    elif need_cmd shasum; then
        shasum -a 256 "$1" | awk '{print $1}'
    else
        die "nenhum utilitario sha256 encontrado" "instale coreutils (sha256sum) ou use macOS com shasum"
    fi
}

download_verify() {
    url=$1
    dest=$2
    expected=$3
    mkdir -p "$(dirname "$dest")"
    _dl_tmp="$dest.tmp.$$"
    log "baixando $(basename "$dest")"
    if ! curl -fsSL -o "$_dl_tmp" "$url"; then
        rm -f "$_dl_tmp"
        die "falha ao baixar $url" "verifique a rede e tente novamente"
    fi
    actual=$(sha256_file "$_dl_tmp")
    if [ "$actual" != "$expected" ]; then
        rm -f "$_dl_tmp"
        die "checksum invalido para $(basename "$dest")" \
            "esperado $expected, obtido $actual; nao instale e reporte a divergencia"
    fi
    mv "$_dl_tmp" "$dest"
}

backup_file() {
    if [ -f "$1" ]; then
        stamp=$(date -u +%Y%m%dT%H%M%SZ)
        cp -p "$1" "$1.bak.$stamp"
        log "backup: $1.bak.$stamp"
    fi
}

run_or_dry() {
    if [ "$DRY_RUN" -eq 1 ]; then
        log "[dry-run] $*"
        return 0
    fi
    "$@"
}

version_ge() {
    # version_ge A B -> sucesso quando A >= B (comparacao numerica por componentes)
    awk -v a="$1" -v b="$2" 'BEGIN {
        na = split(a, x, ".");
        nb = split(b, y, ".");
        n = (na > nb) ? na : nb;
        for (i = 1; i <= n; i++) {
            ai = (i <= na) ? x[i] + 0 : 0;
            bi = (i <= nb) ? y[i] + 0 : 0;
            if (ai > bi) exit 0;
            if (ai < bi) exit 1;
        }
        exit 0;
    }'
}

validate_profile() {
    case "$PROFILE" in
        minimal | full) ;;
        *) die "profile invalido: $PROFILE" "use --profile minimal ou --profile full" ;;
    esac
}

agent_enabled() {
    case ",$AGENTS," in
        *",$1,"*) return 0 ;;
        *) return 1 ;;
    esac
}

validate_agents() {
    old_ifs=$IFS
    IFS=','
    for agent in $AGENTS; do
        case "$agent" in
            claude | codex | opencode | cursor | copilot | antigravity | gemini) ;;
            *)
                IFS=$old_ifs
                die "agente desconhecido: $agent" \
                    "use --agents com a lista: claude,codex,opencode,cursor,copilot,antigravity"
                ;;
        esac
    done
    IFS=$old_ifs
}

parse_common_args() {
    PREFIX="${PREFIX:-$HOME/.local}"
    PROFILE="${PROFILE:-minimal}"
    AGENTS="${AGENTS:-claude,codex,opencode,cursor,copilot,antigravity}"
    DRY_RUN="${DRY_RUN:-0}"
    YES="${YES:-0}"
    INSTALL_SHOW_HELP="${INSTALL_SHOW_HELP:-0}"
    while [ "$#" -gt 0 ]; do
        case "$1" in
            --prefix)
                [ "$#" -ge 2 ] || die "--prefix exige um valor" "ex.: --prefix \"$HOME/.local\""
                PREFIX="$2"
                shift 2
                ;;
            --prefix=*) PREFIX="${1#*=}" && shift ;;
            --profile)
                [ "$#" -ge 2 ] || die "--profile exige um valor" "use minimal ou full"
                PROFILE="$2"
                shift 2
                ;;
            --profile=*) PROFILE="${1#*=}" && shift ;;
            --agents)
                [ "$#" -ge 2 ] || die "--agents exige um valor" "ex.: --agents claude,codex,opencode"
                AGENTS="$2"
                shift 2
                ;;
            --agents=*) AGENTS="${1#*=}" && shift ;;
            --dry-run) DRY_RUN=1 && shift ;;
            --yes | -y) YES=1 && shift ;;
            -h | --help) INSTALL_SHOW_HELP=1 && shift ;;
            *) die "argumento desconhecido: $1" "use --help para ver as opcoes" ;;
        esac
    done
    PREFIX=${PREFIX%/}
    TOOLKIT_LIB="$PREFIX/lib/agent-code-toolkit"
    TOOLKIT_SHARE="$PREFIX/share/agent-code-toolkit"
    # Read by installer scripts that source this file.
    # shellcheck disable=SC2034
    TOOLKIT_STATE="$TOOLKIT_SHARE/state"
}

confirm() {
    [ "$YES" -eq 1 ] || [ "$DRY_RUN" -eq 1 ]
}

require_file() {
    [ -f "$1" ] || die "arquivo obrigatorio ausente: $1" "$2"
}

require_dir() {
    [ -d "$1" ] || die "diretorio obrigatorio ausente: $1" "$2"
}

copy_tree() {
    # copy_tree SRC DEST
    # Copia apenas arquivos de distribuicao, podando ambiente e runtime.
    src=$1
    dest=$2
    (
        cd "$src" || exit 1
        find . \
            \( -name .venv -o -name node_modules -o -name __pycache__ -o -name .git \
               -o -name .pytest_cache -o -name .ruff_cache -o -name .mypy_cache \
               -o -name dist -o -name coverage -o -name .report -o -name .install-state -o -name vendor \) -prune -o \
            \( -name '*.pyc' -o -name '.DS_Store' \) -prune -o \
            -type f -print
    ) | while IFS= read -r file; do
        rel=${file#./}
        mkdir -p "$dest/$(dirname "$rel")"
        cp -p "$src/$rel" "$dest/$rel"
    done
}

safe_prefix_check() {
    case "$PREFIX" in
        "" | "/" | "$HOME" | "$HOME/")
            die "prefix inseguro: '$PREFIX'" "use --prefix \"\$HOME/.local\" ou outro subdiretorio dedicado"
            ;;
    esac
    case "$TOOLKIT_LIB" in
        */agent-code-toolkit) ;;
        *) die "prefix invalido: $PREFIX" "o destino calculado nao termina em agent-code-toolkit" ;;
    esac
}
