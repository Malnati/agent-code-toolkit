#!/bin/sh
# Ubuntu headless deployment. Only OS provisioning runs as root.

deployment_plan() {
    deployment_mcp install --dry-run --json
}

deployment_mcp() {
    action=$1
    shift
    python3 -B "$SCRIPT_DIR/mcp_install.py" "$action" --scope user \
        --repo "$HOME" --prefix "$deployment_prefix" --agents codex --servers ast-grep,serena "$@"
}

configure_orca_systemd_path() {
    _prefix=${deployment_prefix:-${PREFIX:-"$HOME/.local/agent-code-toolkit"}}
    _prefix_bin="$_prefix/bin"
    _user_local_bin="$HOME/.local/bin"
    _npm_global_bin="$HOME/.npm-global/bin"
    _unit_dir="$HOME/.config/systemd/user"
    _dropin_dir="$_unit_dir/orca-serve.service.d"
    _dropin_file="$_dropin_dir/10-agent-code-toolkit.conf"

    if [ ! -f "$_unit_dir/orca-serve.service" ] && ! command -v orca-ide >/dev/null 2>&1; then
        return 0
    fi

    mkdir -p "$_dropin_dir"
    cat > "$_dropin_file" <<EOF
[Service]
Environment="PATH=$_prefix_bin:$_user_local_bin:$_npm_global_bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"
Environment="AGENT_CODE_TOOLKIT_PREFIX=$_prefix"
EOF

    if [ -n "${XDG_RUNTIME_DIR:-}" ] || [ -d "/run/user/$(id -u)" ]; then
        XDG_RUNTIME_DIR=${XDG_RUNTIME_DIR:-"/run/user/$(id -u)"}
        export XDG_RUNTIME_DIR
        systemctl --user import-environment PATH AGENT_CODE_TOOLKIT_PREFIX 2>/dev/null || true
        systemctl --user daemon-reload 2>/dev/null || true
        if systemctl --user is-active --quiet orca-serve.service 2>/dev/null; then
            systemctl --user restart orca-serve.service 2>/dev/null || true
        fi
    fi
}

deployment_release() (
    name=$1
    executable=$2
    release=$(python3 -B - "$REPO_ROOT/manifest/sources.lock" "$name" "$(platform_id)" <<'PY'
import json
import sys

with open(sys.argv[1], encoding="utf-8") as manifest:
    pin = next(pin for pin in json.load(manifest)["pinned_third_party"] if pin["name"] == sys.argv[2])
platform = sys.argv[3]
print(pin["version"], pin["url"], pin["filenames"][platform], pin["assets"][platform])
PY
    )
    read -r version base asset digest <<EOF_RELEASE
$release
EOF_RELEASE
    log "$name $version ($asset, SHA-256 $digest)"
    [ "$deployment_dry" = 0 ] || exit 0

    # A compatible operator-managed installation can stay in use.
    existing=$(command -v "$executable" || true)
    minimum=$version
    case "$name" in
        orca) minimum=1.4.293 ;;
        node) minimum=22.18.0 ;;
    esac
    if [ -n "$existing" ]; then
        current=$("$existing" --version 2>/dev/null | sed -nE '1s/^(codex-cli |uv |v)?([0-9]+\.[0-9]+\.[0-9]+)( .*)?$/\2/p')
        if [ -n "$current" ] && version_ge "$current" "$minimum"; then
            if [ "$name" != node ] || need_cmd npm; then
                log "Reutilizando $existing ($current)"
                exit 0
            fi
        fi
    fi

    runtimes="$deployment_prefix/lib/agent-code-toolkit-runtimes"
    mkdir -p "$runtimes" "$deployment_prefix/bin"
    work=$(mktemp -d "$runtimes/.download.XXXXXX")
    trap 'rm -rf "$work"' EXIT
    destination="$runtimes/$name-$version"
    if [ ! -x "$destination/bin/$executable" ]; then
        download_verify "$base/$asset" "$work/$asset" "$digest"
        mkdir -p "$work/runtime/bin"
        case "$name" in
            codex)
                tar -xzf "$work/$asset" -C "$work/runtime"
                [ -x "$work/runtime/bin/codex-code-mode-host" ] || die "Pacote Codex sem code-mode host"
                ;;
            uv)
                tar -xzf "$work/$asset" --strip-components=1 -C "$work/runtime/bin"
                ;;
            node | orca)
                tar -xf "$work/$asset" --strip-components=1 -C "$work/runtime"
                ;;
        esac
        [ -x "$work/runtime/bin/$executable" ] || die "Executável ausente no release: $name"
        mv -T "$work/runtime" "$destination"
    fi
    ln -sfn "$destination/bin/$executable" "$deployment_prefix/bin/$executable"
    if [ "$name" = node ]; then
        ln -sfn "$destination/bin/npm" "$deployment_prefix/bin/npm"
    fi
)

deployment_doctor() {
    result=0
    log "== Dependências =="
    for tool in python3 node npm uv codex orca-ide ls-lint ast-grep analyze-similarity mantis-guard ruff basedpyright; do
        if ! command -v "$tool"; then
            err "Ausente: $tool"
            result=1
        fi
    done
    python3 -B "$SCRIPT_DIR/verify.py" --prefix "$deployment_prefix" || result=1
    log "== Registro dos MCPs ast-grep e Serena =="
    deployment_mcp doctor --require-ready || result=1
    log "== Hooks, prontidão dos MCPs e PATH do Orca =="
    python3 -B "$SCRIPT_DIR/codex-orca-doctor.py" "$deployment_prefix" || result=1
    if need_cmd codex; then
        codex mcp list >/dev/null || result=1
    fi
    log "== Serviço Orca =="
    if systemctl --user is-active --quiet orca-serve.service; then
        log "orca-serve.service ativo"
    else
        err "orca-serve.service inativo ou gerenciador de usuário indisponível"
        result=1
    fi
    return "$result"
}

deployment_serena() {
    runtime=$(python3 -B - "$SCRIPT_DIR" "$REPO_ROOT" "$deployment_prefix" <<'PYTHON'
import sys
from pathlib import Path

sys.path.insert(0, sys.argv[1])
from mcp_dependencies import location, ready, requirements

path = location(Path(sys.argv[3]), requirements(Path(sys.argv[2]), "serena"))
if not ready(path, "serena"):
    sys.exit("Runtime Serena ausente. Aplique primeiro o perfil codex-orca.")
print(path / "venv/bin/python")
PYTHON
    )
    "$runtime" -B "$SCRIPT_DIR/codex-orca-serena.py" "$deployment_prefix" "$@"
}

deployment_user() {
    export PATH="$deployment_prefix/bin:$HOME/.local/bin:$HOME/.npm-global/bin:/usr/local/bin:/usr/bin:/bin"
    export XDG_RUNTIME_DIR="/run/user/$(id -u)"
    export DBUS_SESSION_BUS_ADDRESS="unix:path=$XDG_RUNTIME_DIR/bus"

    if [ -n "$deployment_repo" ]; then
        checkout=$(git -C "$deployment_repo" rev-parse --show-toplevel)
        if [ -e "$checkout/.ls-lint.yml" ] || [ -L "$checkout/.ls-lint.yml" ]; then
            log "Preservando $checkout/.ls-lint.yml"
        elif [ "$deployment_dry" = 1 ]; then
            "$REPO_ROOT/bin/mantis-init" "$checkout" --profile adapt-existing --template "$deployment_template" --dry-run
        else
            "$deployment_prefix/bin/mantis-init" "$checkout" --profile adapt-existing --template "$deployment_template"
        fi
        if [ "$deployment_template" = python ] && [ "$deployment_dry" = 0 ]; then
            deployment_serena "$checkout"
        fi
        return
    fi
    if [ "$deployment_action" = doctor ]; then
        deployment_doctor
        return
    fi
    if [ "$deployment_dry" = 1 ] || [ -z "$deployment_approval" ]; then
        deployment_plan
        [ "$deployment_dry" = 1 ] || die "Use --approve-deps com o SHA-256 do plano acima."
        return
    fi

    CODEX_ORCA_MCP_APPROVAL="$deployment_approval" \
        sh "$SCRIPT_DIR/install.sh" --toolkit-internal "$deployment_action" \
        --prefix "$deployment_prefix" --profile full --agents codex --yes
    deployment_serena
    python3 -B "$SCRIPT_DIR/codex-orca-doctor.py" "$deployment_prefix" --trust-installed-hooks
    for target in "$HOME/.codex" "$HOME/.config/orca"; do
        mkdir -p "$target"
        if [ ! -e "$target/.ls-lint.yml" ] && [ ! -L "$target/.ls-lint.yml" ]; then
            (set -C; cat "$SCRIPT_DIR/assets/codex-orca/${target##*/}.ls-lint.yml" > "$target/.ls-lint.yml")
        fi
    done
    unit=$(systemctl --user show --property=LoadState --value orca-serve.service)
    if [ "$unit" = not-found ]; then
        orca-ide serve service install --command "$(command -v orca-ide)" --bind 127.0.0.1 --refuse-public
    fi
    environment=$(systemctl --user show --property=Environment --value orca-serve.service)
    printf '%s\n' "$environment" | python3 -B "$SCRIPT_DIR/codex-orca-service.py" "$deployment_prefix"
    systemctl --user daemon-reload
    configure_orca_systemd_path
    deployment_doctor
}

codex_orca() {
    deployment_action=$1
    shift
    deployment_name= deployment_prefix= deployment_repo= deployment_template= deployment_approval=
    deployment_dry=0 deployment_yes=0
    while [ "$#" -gt 0 ]; do
        case "$1" in
            --dry-run) deployment_dry=1; shift; continue ;;
            --yes | -y) deployment_yes=1; shift; continue ;;
        esac
        [ "$#" -ge 2 ] || die "Falta valor para $1"
        case "$1" in
            --deployment) [ "$2" = codex-orca ] || die "Deployment desconhecido: $2" ;;
            --target-user) deployment_name=$2 ;;
            --prefix) deployment_prefix=$2 ;;
            --repo) deployment_repo=$2 ;;
            --template) deployment_template=$2 ;;
            --approve-deps) deployment_approval=$2 ;;
            *) die "Opção inválida para codex-orca: $1" ;;
        esac
        shift 2
    done
    case "$deployment_action" in
        check) deployment_dry=1 ;;
        install | upgrade | doctor) ;;
        *) die "codex-orca aceita check, install, upgrade e doctor" ;;
    esac
    [ "$(detect_os)" = linux ] || die "codex-orca requer Ubuntu com systemd"
    [ -n "$deployment_name" ] || die "--target-user é obrigatório"
    account=$(getent passwd "$deployment_name") || die "Usuário inexistente: $deployment_name"
    IFS=: read -r deployment_user_name passwd_field deployment_uid group_field gecos_field deployment_home shell_field <<EOF_ACCOUNT
$account
EOF_ACCOUNT
    [ "$deployment_uid" -gt 0 ] || die "O usuário-alvo precisa ser não root"
    [ -d "$deployment_home" ] || die "Diretório pessoal inexistente: $deployment_home"
    deployment_prefix=${deployment_prefix:-"$deployment_home/.local/agent-code-toolkit"}
    deployment_prefix=${deployment_prefix%/}
    case "$deployment_prefix" in
        "$deployment_home"/*) ;;
        *) die "O prefixo precisa ser um subdiretório absoluto do usuário-alvo" ;;
    esac
    case "$deployment_prefix/" in
        */../* | */./* | *//* | *:*) die "Use um prefixo absoluto normalizado e sem ':'" ;;
    esac
    case "$deployment_repo:$deployment_template" in
        :) ;;
        :* | *:) die "Use --repo junto com --template python|typescript" ;;
        *:python | *:typescript)
            case "$deployment_action" in
                install | check) ;;
                *) die "Use install para aderir um checkout" ;;
            esac
            deployment_repo=$(realpath -m -- "$deployment_repo")
            ;;
        *) die "Template inválido: $deployment_template" ;;
    esac

    if [ "$deployment_action" != doctor ] && [ "$deployment_dry" = 0 ]; then
        [ "$deployment_yes" = 1 ] || die "Revise com --dry-run e aplique com --yes"
    fi
    shift_to_user=0
    if [ "$(id -u)" != "$deployment_uid" ]; then
        if [ "$(id -u)" = 0 ]; then
            shift_to_user=1
        elif [ "$deployment_dry" = 0 ]; then
            die "Execute como root ou como o próprio usuário-alvo"
        fi
    fi

    if [ -z "$deployment_repo" ] && [ "$deployment_action" != doctor ]; then
        log "Usuário: $deployment_user_name ($deployment_uid), HOME=$deployment_home"
        log "Prefixo e executáveis: $deployment_prefix/bin"
        log "Configuração: $deployment_home/.codex e $deployment_home/.config/orca"
        log "Sistema Ubuntu 24.04+: bubblewrap ca-certificates curl dbus-user-session git python3 ripgrep tar tmux unzip xz-utils"
        log "Toolkit full: ls-lint $LS_LINT_VERSION, ast-grep $AST_GREP_VERSION, ruff $RUFF_VERSION, basedpyright $BASEDPYRIGHT_VERSION"
        log "Orca: adicionar PATH à unidade existente ou criar orca-serve.service em 127.0.0.1"
        log "systemd: habilitar linger para manter o serviço após logout"
        if [ "$deployment_dry" = 0 ]; then
            [ "$shift_to_user" = 1 ] || die "Install e upgrade da pilha exigem root"
            if [ -n "$deployment_approval" ]; then
                apt-get update
                apt-get install -y --no-install-recommends bubblewrap ca-certificates curl dbus-user-session git python3 ripgrep tar tmux unzip xz-utils
                python3 -c 'import sys; sys.exit(sys.version_info < (3, 12))' || die "Use Ubuntu 24.04 ou posterior com Python 3.12+"
                loginctl enable-linger "$deployment_user_name"
                systemctl start "user@$deployment_uid.service"
            fi
        fi
    fi

    # Use the same entry point after dropping privileges and discarding the
    # caller's HOME, PATH, CODEX_HOME and XDG environment.
    if [ "$shift_to_user" = 1 ]; then
        exec /usr/sbin/runuser -u "$deployment_user_name" -- env -i \
            HOME="$deployment_home" USER="$deployment_user_name" LOGNAME="$deployment_user_name" \
            PATH=/usr/local/bin:/usr/bin:/bin sh "$SCRIPT_DIR/install.sh" --codex-orca-user \
            "$deployment_action" "$deployment_prefix" "$deployment_dry" \
            "$deployment_approval" "$deployment_repo" "$deployment_template"
    fi
    HOME=$deployment_home
    export HOME
    codex_orca_as_user "$deployment_action" "$deployment_prefix" "$deployment_dry" \
        "$deployment_approval" "$deployment_repo" "$deployment_template"
}

codex_orca_as_user() {
    [ "$(id -u)" != 0 ] || die "A configuração de perfil exige um usuário não root"
    deployment_action=$1 deployment_prefix=$2 deployment_dry=$3
    deployment_approval=$4 deployment_repo=$5 deployment_template=$6
    export PATH="$deployment_prefix/bin:$HOME/.local/bin:$HOME/.npm-global/bin:/usr/local/bin:/usr/bin:/bin"
    unset CODEX_HOME XDG_CONFIG_HOME
    if [ -z "$deployment_repo" ] && [ "$deployment_action" != doctor ]; then
        if [ "$deployment_dry" = 0 ] && [ -n "$deployment_approval" ]; then
            [ "$(realpath -m -- "$deployment_prefix")" = "$deployment_prefix" ] || die "Use um prefixo sem links simbólicos"
            expected=$(deployment_plan | python3 -c 'import json, sys; print(json.load(sys.stdin)["sha256"])')
            [ "$expected" = "$deployment_approval" ] || die "SHA-256 diferente do plano MCP atual"
            mkdir -p "$deployment_prefix"
            exec 9>"$deployment_prefix/.deployment.lock"
            flock 9
        else
            deployment_dry=1
        fi
        deployment_release node node
        deployment_release uv uv
        deployment_release codex codex
        deployment_release orca orca-ide
        if [ "$deployment_dry" = 1 ]; then
            log "Python 3.13 para os MCPs (uv python install quando ausente)"
        elif ! need_cmd python3.13; then
            UV_PYTHON_BIN_DIR="$deployment_prefix/bin" uv python install --no-config 3.13
        fi
    fi
    deployment_user
    [ "$deployment_dry" = "$3" ] || die "Aplique com --approve-deps e o SHA-256 do plano."
}
