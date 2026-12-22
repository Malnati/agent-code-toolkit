#!/bin/sh
# Ubuntu headless Codex deployment. Only OS provisioning runs as root.

deployment_plan() {
    deployment_mcp install --dry-run --json
}

deployment_workspace() {
    /usr/bin/python3 -IB "$SCRIPT_DIR/codex-workspace.py" "$deployment_prefix" \
        --configure "$1" "$deployment_workspace_root"
}

deployment_mcp() {
    action=$1
    shift
    python3 -B "$SCRIPT_DIR/mcp_install.py" "$action" --scope user \
        --repo "$HOME" --prefix "$deployment_prefix" --agents codex --servers ast-grep,serena "$@"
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
    if [ "$name" = node ]; then
        minimum=22.18.0
    fi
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
            node)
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
    for tool in python3 node npm uv codex ls-lint ast-grep analyze-similarity mantis-guard ruff basedpyright; do
        if ! command -v "$tool"; then
            err "Ausente: $tool"
            result=1
        fi
    done
    python3 -B "$SCRIPT_DIR/verify.py" --prefix "$deployment_prefix" || result=1
    /usr/bin/python3 -IB "$SCRIPT_DIR/codex_deployment.py" "$deployment_prefix" check "$CODEX_VPS_DEPLOYMENT" || result=1
    log "== Registro dos MCPs ast-grep e Serena =="
    deployment_mcp doctor --require-ready || result=1
    log "== Hooks, políticas e prontidão dos MCPs Codex =="
    python3 -B "$SCRIPT_DIR/codex-doctor.py" "$deployment_prefix" || result=1
    if need_cmd codex; then
        codex mcp list >/dev/null || result=1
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
    sys.exit("Runtime Serena ausente. Aplique primeiro o perfil codex-vps.")
print(path / "venv/bin/python")
PYTHON
    )
    "$runtime" -B "$SCRIPT_DIR/codex-serena.py" "$deployment_prefix" "$@"
}

deployment_user() {
    export PATH="$deployment_prefix/bin:$HOME/.local/bin:$HOME/.npm-global/bin:/usr/local/bin:/usr/bin:/bin"

    if [ -n "$deployment_repo" ]; then
        checkout=$(git -C "$deployment_repo" rev-parse --show-toplevel)
        if [ "$deployment_dry" = 1 ]; then
            "$REPO_ROOT/bin/mantis-init" "$checkout" --profile adapt-existing --template "$deployment_template" --dry-run
        else
            "$REPO_ROOT/bin/mantis-init" "$checkout" --profile adapt-existing --template "$deployment_template"
        fi
        if [ -f "$checkout/.serena/project.yml" ] && [ "$deployment_dry" = 0 ]; then
            deployment_serena "$checkout"
        fi
        return
    fi
    if [ "$deployment_action" = doctor ]; then
        deployment_doctor
        return
    fi
    if [ "$deployment_dry" = 1 ] || [ -z "$deployment_approval" ]; then
        deployment_workspace plan
        deployment_plan
        [ "$deployment_dry" = 1 ] || die "Use --approve-deps com o SHA-256 do plano acima."
        return
    fi

    CODEX_RESTRICTED_PROFILE=1 CODEX_MCP_APPROVAL="$deployment_approval" \
        sh "$SCRIPT_DIR/install.sh" --toolkit-internal "$deployment_action" \
        --prefix "$deployment_prefix" --profile full --agents codex --yes
    deployment_serena
    python3 -B "$SCRIPT_DIR/codex-doctor.py" "$deployment_prefix" --trust-installed-hooks
    codex_dir="${CODEX_HOME:-"$HOME/.codex"}"
    mkdir -p "$codex_dir"
    if [ ! -e "$codex_dir/.ls-lint.yml" ] && [ ! -L "$codex_dir/.ls-lint.yml" ]; then
        (set -C; cat "$SCRIPT_DIR/assets/codex/.codex.ls-lint.yml" > "$codex_dir/.ls-lint.yml")
    fi
    deployment_workspace save
    /usr/bin/python3 -IB "$SCRIPT_DIR/codex_deployment.py" "$deployment_prefix" save "$CODEX_VPS_DEPLOYMENT"
}

codex_vps() {
    deployment_action=$1
    shift
    deployment_profile=''
    deployment_name='' deployment_prefix='' deployment_repo='' deployment_template='' deployment_approval=''
    deployment_dry=0 deployment_yes=0 deployment_workspace_root='' deployment_user_only=0
    while [ "$#" -gt 0 ]; do
        case "$1" in
            --user-only)
                [ "$deployment_user_only" = 0 ] || die "--user-only repetido" "informe a opção uma única vez"
                deployment_user_only=1; shift; continue ;;
            --dry-run) deployment_dry=1; shift; continue ;;
            --yes | -y) deployment_yes=1; shift; continue ;;
        esac
        [ "$#" -ge 2 ] || die "Falta valor para $1"
        case "$1" in
            --deployment)
                [ -z "$deployment_profile" ] || die "Informe apenas um deployment"
                case "$2" in
                    codex-vps | codex-vps-development) deployment_profile=$2 ;;
                    *) die "Deployment desconhecido: $2" ;;
                esac ;;
            --target-user) deployment_name=$2 ;;
            --prefix) deployment_prefix=$2 ;;
            --repo) deployment_repo=$2 ;;
            --workspace-root)
                case "$2" in
                    /*) deployment_workspace_root=$2 ;;
                    *) die "Raiz de workspaces inválida." "informe um diretório absoluto com --workspace-root" ;;
                esac ;;
            --template) deployment_template=$2 ;;
            --approve-deps) deployment_approval=$2 ;;
            *) die "Opção inválida para codex-vps: $1" ;;
        esac
        shift 2
    done
    [ -n "$deployment_profile" ] || die "Informe --deployment"
    case "$deployment_action" in
        check) deployment_dry=1 ;;
        install | upgrade | doctor) ;;
        *) die "$deployment_profile aceita check, install, upgrade e doctor" ;;
    esac
    if [ -n "$deployment_workspace_root" ]; then
        case "$deployment_action:$deployment_repo" in
            install: | upgrade:) ;;
            *) die "--workspace-root fora de install ou upgrade." "use o deployment $deployment_profile sem --repo" ;;
        esac
    fi
    [ "$(detect_os)" = linux ] || die "$deployment_profile requer Ubuntu Linux"
    [ -n "$deployment_name" ] || die "--target-user é obrigatório"
    account=$(getent passwd "$deployment_name") || die "Usuário inexistente: $deployment_name"
    IFS=: read -r deployment_user_name _ deployment_uid _ _ deployment_home _ <<EOF_ACCOUNT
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
    if [ -n "$deployment_repo" ]; then deployment_template=${deployment_template:-auto}; fi
    case "$deployment_repo:$deployment_template" in
        :) ;;
        :* | *:) die "Use --repo junto com --template python|typescript" ;;
        *:auto | *:python | *:typescript | *:react | *:sspa | *:django | *:mixed | *:automation | *:docs | *:runbooks)
            case "$deployment_action" in
                install | upgrade | check) ;;
                *) die "Use install ou upgrade para aderir um checkout" ;;
            esac
            deployment_repo=$(realpath -m -- "$deployment_repo")
            ;;
        *) die "Template inválido: $deployment_template" ;;
    esac

    if [ "$deployment_action" != doctor ] && [ "$deployment_dry" = 0 ]; then
        [ "$deployment_yes" = 1 ] || die "Revise com --dry-run e aplique com --yes"
    fi
    if [ "$deployment_user_only" = 1 ]; then
        [ "$deployment_profile:$deployment_action:$deployment_repo" = codex-vps-development:upgrade: ] ||
            die "--user-only requer upgrade de codex-vps-development" "retire --repo e confira o deployment"
        [ "$(id -u)" = "$deployment_uid" ] ||
            die "Conta divergente para --user-only" "execute como o usuário-alvo sem sudo"
        [ "$(realpath -m -- "$deployment_prefix")" = "$deployment_prefix" ] &&
            [ -f "$deployment_prefix/share/agent-code-toolkit/state/install.json" ] &&
            [ -x "$deployment_prefix/bin/toolkit-doctor" ] &&
            [ -w "$deployment_prefix" ] &&
            [ "$(stat -c %u -- "$deployment_prefix")" = "$deployment_uid" ] ||
            die "Prefixo ausente, indireto ou de outra conta" "confira --prefix e a instalação anterior"
        if [ "$deployment_dry" = 0 ] && [ -z "$deployment_approval" ]; then
            die "Plano MCP ausente" "simule com --dry-run e informe --approve-deps com o SHA-256 obtido"
        fi
        for package in bubblewrap ca-certificates curl git python3 ripgrep tar tmux unzip xz-utils util-linux; do
            package_state=$(dpkg-query -W -f='${db:Status-Status}' "$package" 2>/dev/null) || package_state=''
            [ "$package_state" = installed ] ||
                die "Pacote ausente ou indisponível: $package" "solicite o provisionamento do pacote e repita o plano"
        done
        python_version=$(dpkg-query -W -f='${Version}' python3 2>/dev/null) || python_version=''
        dpkg --compare-versions "$python_version" ge 3.12 2>/dev/null ||
            die "Python do Ubuntu incompatível" "confira o provisionamento de Python 3.12 ou superior"

        # Reuse the normal unprivileged stage with a clean environment. Keep
        # installer details out of the terminal and never forward a Git token.
        result=0
        summary=$(/usr/bin/env -i HOME="$deployment_home" USER="$deployment_user_name" \
            LOGNAME="$deployment_user_name" CODEX_VPS_DEPLOYMENT="$deployment_profile" \
            PATH=/usr/local/bin:/usr/bin:/bin /bin/sh "$SCRIPT_DIR/install.sh" --codex-vps-user \
            "$deployment_action" "$deployment_prefix" "$deployment_dry" \
            "$deployment_approval" "" "" "$deployment_workspace_root" 2>&1) || result=$?
        if [ "$result" != 0 ]; then
            case "$summary" in
                *"SHA-256 diferente"*) advice="gere novamente o plano e confira --approve-deps" ;;
                *"Atualização concorrente"*) advice="confira a operação ativa antes de repetir" ;;
                *) advice="confira o prefixo, as dependências e o diagnóstico toolkit-doctor" ;;
            esac
            printf '[ERRO] Upgrade do usuário falhou (%s). Próximo passo: %s.\n' "$result" "$advice" >&2
            exit "$result"
        fi
        if [ "$deployment_dry" = 1 ]; then
            plan_json=$(printf '%s\n' "$summary" | sed -n '/^{/,$ { p; /^}/q; }')
            [ -n "$plan_json" ] || die "Plano MCP indisponível" "confira a instalação e repita --dry-run"
            printf '[LOG] %s em %s, sem APT. Próximo passo: revise o plano e o SHA-256 antes de aplicar.\n' \
                "$deployment_profile" "$deployment_prefix" >&2
            printf '%s\n' "$plan_json"
        else
            printf '%s\n' '[LOG] Upgrade do usuário concluído. Próximo passo: execute toolkit-doctor e confira o perfil em uma nova sessão.'
        fi
        return 0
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
        log "Deployment: $deployment_profile"
        log "Usuário: $deployment_user_name ($deployment_uid), HOME=$deployment_home"
        log "Prefixo e executáveis: $deployment_prefix/bin"
        log "Configuração: $deployment_home/.codex"
        log "Sistema Ubuntu 24.04+: bubblewrap ca-certificates curl git python3 ripgrep tar tmux unzip xz-utils"
        log "Toolkit full: ls-lint $LS_LINT_VERSION, ast-grep $AST_GREP_VERSION, ruff $RUFF_VERSION, basedpyright $BASEDPYRIGHT_VERSION"
        if [ "$deployment_dry" = 0 ]; then
            [ "$shift_to_user" = 1 ] || die "Install e upgrade da pilha exigem root"
            if [ -n "$deployment_approval" ]; then
                apt-get update
                apt-get install -y --no-install-recommends bubblewrap ca-certificates curl git python3 ripgrep tar tmux unzip xz-utils
                python3 -c 'import sys; sys.exit(sys.version_info < (3, 12))' || die "Use Ubuntu 24.04 ou posterior com Python 3.12+"
            fi
        fi
    fi

    # Use the same entry point after dropping privileges and discarding the
    # caller's HOME, PATH, CODEX_HOME and XDG environment.
    if [ "$shift_to_user" = 1 ]; then
        exec /usr/sbin/runuser -u "$deployment_user_name" -- env -i \
            HOME="$deployment_home" USER="$deployment_user_name" LOGNAME="$deployment_user_name" \
            CODEX_VPS_DEPLOYMENT="$deployment_profile" \
            PATH=/usr/local/bin:/usr/bin:/bin sh "$SCRIPT_DIR/install.sh" --codex-vps-user \
            "$deployment_action" "$deployment_prefix" "$deployment_dry" \
            "$deployment_approval" "$deployment_repo" "$deployment_template" "$deployment_workspace_root"
    fi
    HOME=$deployment_home
    export HOME CODEX_VPS_DEPLOYMENT="$deployment_profile"
    codex_vps_as_user "$deployment_action" "$deployment_prefix" "$deployment_dry" \
        "$deployment_approval" "$deployment_repo" "$deployment_template" "$deployment_workspace_root"
}

codex_vps_as_user() {
    [ "$(id -u)" != 0 ] || die "A configuração de perfil exige um usuário não root"
    deployment_action=$1 deployment_prefix=$2 deployment_dry=$3
    deployment_approval=$4 deployment_repo=$5 deployment_template=$6
    deployment_workspace_root=${7-}
    export PATH="$deployment_prefix/bin:$HOME/.local/bin:$HOME/.npm-global/bin:/usr/local/bin:/usr/bin:/bin"
    unset XDG_CONFIG_HOME
    if [ -z "$deployment_repo" ] && [ "$deployment_action" != doctor ]; then
        CODEX_RESTRICTED_PROFILE=1 python3 -B "$SCRIPT_DIR/render_config.py" --engine codex \
            --prefix "$deployment_prefix" --home "$HOME" --dry-run >/dev/null
        if [ "$deployment_dry" = 0 ] && [ -n "$deployment_approval" ]; then
            [ "$(realpath -m -- "$deployment_prefix")" = "$deployment_prefix" ] || die "Use um prefixo sem links simbólicos"
            expected=$(deployment_plan | python3 -c 'import json, sys; print(json.load(sys.stdin)["sha256"])')
            [ "$expected" = "$deployment_approval" ] || die "SHA-256 diferente do plano MCP atual"
            mkdir -p "$deployment_prefix"
            [ ! -L "$deployment_prefix/.deployment.lock" ] || die "Lock inválido" "confira o prefixo e o arquivo de lock"
            exec 9>>"$deployment_prefix/.deployment.lock"
            flock -n 9 || die "Atualização concorrente" "confira a operação ativa antes de repetir"
            deployment_workspace check
        else
            deployment_dry=1
        fi
        deployment_release node node
        deployment_release uv uv
        deployment_release codex codex
        if [ "$deployment_dry" = 1 ]; then
            log "Python 3.13 para os MCPs (uv python install quando ausente)"
        elif ! need_cmd python3.13; then
            UV_PYTHON_BIN_DIR="$deployment_prefix/bin" uv python install --no-config 3.13
        fi
    fi
    deployment_user
    [ "$deployment_dry" = "$3" ] || die "Aplique com --approve-deps e o SHA-256 do plano."
}
