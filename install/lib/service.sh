#!/bin/sh
# Servico de usuario do ai-memory (LaunchAgent no macOS, systemd --user no Linux).
# Nao executar diretamente.

SERVICE_LABEL="com.malnati.agent-code-toolkit.ai-memory"
SERVICE_NAME="agent-code-toolkit-ai-memory"

service_supported() {
    [ "$PROFILE" = "memory" ] || [ "$PROFILE" = "full" ]
}

install_service() {
    service_supported || return 0
    if [ "$NO_SERVICE" -eq 1 ]; then
        log "servico: ignorado por --no-service"
        return 0
    fi
    if [ "$DRY_RUN" -eq 1 ]; then
        log "[dry-run] instalar servico de usuario do ai-memory na porta $PORT"
        return 0
    fi
    memory_bin="$PREFIX/bin/ai-memory"
    if [ ! -x "$memory_bin" ]; then
        warn "ai-memory ausente em $memory_bin; servico nao instalado"
        return 0
    fi
    case "$(detect_os)" in
        darwin) install_service_launchd "$memory_bin" ;;
        linux) install_service_systemd "$memory_bin" ;;
        *) warn "servico nao suportado em $(detect_os); inicie ai-memory manualmente" ;;
    esac
}

install_service_launchd() {
    memory_bin=$1
    plist="$HOME/Library/LaunchAgents/$SERVICE_LABEL.plist"
    log_dir="$HOME/Library/Logs/agent-code-toolkit"
    mkdir -p "$(dirname "$plist")" "$log_dir"
    if launchctl print "gui/$(id -u)/$SERVICE_LABEL" >/dev/null 2>&1; then
        launchctl bootout "gui/$(id -u)/$SERVICE_LABEL" >/dev/null 2>&1 || true
    fi
    cat >"$plist" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key>
  <string>$SERVICE_LABEL</string>
  <key>ProgramArguments</key>
  <array>
    <string>$memory_bin</string>
    <string>serve</string>
    <string>--transport</string>
    <string>http</string>
    <string>--bind</string>
    <string>127.0.0.1:$PORT</string>
    <string>--enable-web</string>
  </array>
  <key>RunAtLoad</key>
  <true/>
  <key>KeepAlive</key>
  <true/>
  <key>ProcessType</key>
  <string>Interactive</string>
  <key>StandardOutPath</key>
  <string>$log_dir/stdout.log</string>
  <key>StandardErrorPath</key>
  <string>$log_dir/stderr.log</string>
</dict>
</plist>
EOF
    launchctl bootstrap "gui/$(id -u)" "$plist" >/dev/null 2>&1 ||
        launchctl load -w "$plist" >/dev/null 2>&1 ||
        warn "nao foi possivel carregar $plist; carregue manualmente"
    log "servico: $plist (porta $PORT)"
}

install_service_systemd() {
    memory_bin=$1
    unit_dir="$HOME/.config/systemd/user"
    unit="$unit_dir/$SERVICE_NAME.service"
    mkdir -p "$unit_dir"
    cat >"$unit" <<EOF
[Unit]
Description=ai-memory MCP server (agent-code-toolkit)
After=network.target

[Service]
Type=simple
ExecStart=$memory_bin serve --transport http --bind 127.0.0.1:$PORT --enable-web
Restart=on-failure
RestartSec=5

[Install]
WantedBy=default.target
EOF
    if need_cmd systemctl; then
        systemctl --user daemon-reload >/dev/null 2>&1 || true
        systemctl --user enable --now "$SERVICE_NAME.service" >/dev/null 2>&1 ||
            warn "nao foi possivel habilitar $unit; rode systemctl --user enable --now $SERVICE_NAME"
    else
        warn "systemctl ausente; unidade criada em $unit"
    fi
    log "servico: $unit (porta $PORT)"
}

uninstall_service() {
    case "$(detect_os)" in
        darwin)
            plist="$HOME/Library/LaunchAgents/$SERVICE_LABEL.plist"
            if [ "$DRY_RUN" -eq 1 ]; then
                log "[dry-run] remover $plist"
                return 0
            fi
            if [ -f "$plist" ]; then
                launchctl bootout "gui/$(id -u)/$SERVICE_LABEL" >/dev/null 2>&1 ||
                    launchctl unload -w "$plist" >/dev/null 2>&1 || true
                rm -f "$plist"
                log "removido: $plist"
            fi
            ;;
        linux)
            unit="$HOME/.config/systemd/user/$SERVICE_NAME.service"
            if [ "$DRY_RUN" -eq 1 ]; then
                log "[dry-run] remover $unit"
                return 0
            fi
            if [ -f "$unit" ]; then
                if need_cmd systemctl; then
                    systemctl --user disable --now "$SERVICE_NAME.service" >/dev/null 2>&1 || true
                fi
                rm -f "$unit"
                need_cmd systemctl && systemctl --user daemon-reload >/dev/null 2>&1 || true
                log "removido: $unit"
            fi
            ;;
    esac
}

service_status() {
    case "$(detect_os)" in
        darwin)
            if launchctl print "gui/$(id -u)/$SERVICE_LABEL" >/dev/null 2>&1; then
                log "servico: carregado ($SERVICE_LABEL)"
            else
                warn "servico: nao carregado ($SERVICE_LABEL)"
            fi
            ;;
        linux)
            if need_cmd systemctl && systemctl --user is-active --quiet "$SERVICE_NAME.service"; then
                log "servico: ativo ($SERVICE_NAME)"
            else
                warn "servico: inativo ($SERVICE_NAME)"
            fi
            ;;
    esac
}
