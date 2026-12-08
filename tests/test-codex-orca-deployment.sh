#!/bin/sh
# Runs as root in the disposable Ubuntu 24.04 CI VM.
set -eu

work=$1
fresh=toolkit-fresh
upgrade=toolkit-upgrade

as_user() {
    user=$1
    shift
    runuser -u "$user" -- env HOME="/home/$user" XDG_RUNTIME_DIR="/run/user/$(id -u "$user")" "$@"
}

unit() {
    account=$1
    shift
    as_user "$account" systemctl --user "$@" orca-serve.service
}

plan() {
    sh "$1/install/install.sh" "$2" --deployment codex-orca --target-user "$3" --dry-run >"$work/plan"
    sed -n '/^{/,$p' "$work/plan" | jq -er '.sha256 | select(test("^[a-f0-9]{64}$"))'
}

apply() {
    approval=$(plan "$1" "$2" "$3")
    sh "$1/install/install.sh" "$2" --deployment codex-orca --target-user "$3" --yes --approve-deps "$approval"
}

useradd --create-home "$fresh"
useradd --create-home "$upgrade"
fresh_home="/home/$fresh"
prefix="$fresh_home/.local/agent-code-toolkit"
fresh_unit="$fresh_home/.config/systemd/user/orca-serve.service"
plan "$work/current" install "$fresh"
[ ! -e "$prefix" ]
[ ! -e "$fresh_unit" ]
apply "$work/current" install "$fresh"
unit "$fresh" is-enabled --quiet
unit "$fresh" is-active --quiet
grep -F -- '--bind 127.0.0.1 --refuse-public' "$fresh_unit"
invocation=$(unit "$fresh" show -p InvocationID --value)
[ -n "$invocation" ]
drop="$fresh_unit.d/10-agent-code-toolkit.conf"
drop_stat=$(stat -c '%i %y' "$drop")
apply "$work/current" upgrade "$fresh"
[ "$(unit "$fresh" show -p InvocationID --value)" = "$invocation" ]
[ "$(stat -c '%i %y' "$drop")" = "$drop_stat" ]

session="$fresh_home/session"
mkdir "$session"
cat >"$session/orca-dev" <<'CLI'
#!/bin/sh
case "$*" in
    --version) printf '%s\n' '9.8.7' ;;
    status) printf '%s\n' 'session-cli' ;;
    *) exit 1 ;;
esac
CLI
chmod 0755 "$session/orca-dev"
ln -s orca-dev "$session/orca-ide"
ln -s orca-dev "$session/selected cli"
doctor="$prefix/bin/toolkit-doctor"
as_user "$fresh" env PATH="$session:$prefix/bin:/usr/bin:/bin" "$doctor" >"$work/doctor"
grep -F "CLI Orca da sessão (caminho literal): $session/orca-ide" "$work/doctor"
grep -F 'CLI Orca da sessão (versão): 9.8.7' "$work/doctor"
grep -F 'Daemon Orca (PID principal): ' "$work/doctor"
grep -F 'PATH e AGENT_CODE_TOOLKIT_PREFIX do processo Orca validados.' "$work/doctor"

hook() {
    jq -nc --arg cwd "$fresh_home" --arg cmd "$1" \
        '{cwd: $cwd, tool_name: "Bash", tool_input: {cmd: $cmd}}' |
        as_user "$fresh" env PATH="$session:$prefix/bin:/usr/bin:/bin" \
            "ORCA_CLI_COMMAND=$session/selected cli" "$prefix/bin/mantis-guard" \
            --phase pre --format codex --restricted-shell "$doctor"
}

as_user "$fresh" env PATH="$session:$prefix/bin:/usr/bin:/bin" \
    "ORCA_CLI_COMMAND=$session/selected cli" "$doctor" >"$work/doctor"
literal=$(sed -n 's/^CLI Orca da sessão (caminho literal): //p' "$work/doctor")
[ "$literal" = "'$session/selected cli'" ]
hook "$literal status" | jq -e '. == {}'
[ "$(as_user "$fresh" "$session/selected cli" status)" = session-cli ]
for blocked in '$ORCA_CLI_COMMAND status' "$prefix/bin/orca-ide status" "$literal worktree remove test"; do
    hook "$blocked" | jq -e '.hookSpecificOutput.permissionDecision == "deny"'
done
if as_user "$fresh" env ORCA_CLI_COMMAND=absent "$doctor" >"$work/doctor"; then
    exit 1
fi
grep -F 'consulta indisponível' "$work/doctor"
grep -F 'Unidade Orca: loaded / active' "$work/doctor"
unit "$fresh" stop
if as_user "$fresh" env "ORCA_CLI_COMMAND=$session/orca-dev" "$doctor" >"$work/doctor"; then
    exit 1
fi
grep -F 'CLI Orca da sessão (versão): 9.8.7' "$work/doctor"
grep -F 'Unidade Orca: loaded / inactive' "$work/doctor"

operator="/home/$upgrade/.config/systemd/user/orca-serve.service"
as_user "$upgrade" mkdir -p "$operator.d"
cat >"$operator" <<'UNIT'
[Service]
ExecStart=/usr/bin/sleep infinity
UNIT
printf '[Service]\nEnvironmentFile=%%h/operator.env\n' >"$operator.d/90-operator.conf"
printf 'ORCA_OPERATOR_SETTING=present\n' >"/home/$upgrade/operator.env"
cp "$operator" "$work/operator-unit"
cp "$operator.d/90-operator.conf" "$work/operator-drop-in"
loginctl enable-linger "$upgrade"
systemctl start "user@$(id -u "$upgrade").service"
unit "$upgrade" start
apply "$work/published" install "$upgrade"
invocation=$(unit "$upgrade" show -p InvocationID --value)
apply "$work/current" upgrade "$upgrade"
[ "$(unit "$upgrade" show -p InvocationID --value)" = "$invocation" ]
cmp "$operator" "$work/operator-unit"
cmp "$operator.d/90-operator.conf" "$work/operator-drop-in"

printf 'PATH=/usr/bin:/bin\n' >"/home/$upgrade/operator.env"
cp "/home/$upgrade/operator.env" "$work/conflict"
if apply "$work/current" upgrade "$upgrade" >"$work/conflict-log" 2>&1; then
    exit 1
fi
grep -F 'conflito ou leitura indisponível em EnvironmentFile' "$work/conflict-log"
cmp "/home/$upgrade/operator.env" "$work/conflict"
printf '[Service]\nUnsetEnvironment=AGENT_CODE_TOOLKIT_PREFIX\n' >"$operator.d/99-conflict.conf"
cp "$operator.d/99-conflict.conf" "$work/conflict"
if apply "$work/current" upgrade "$upgrade" >"$work/conflict-log" 2>&1; then
    exit 1
fi
grep -F 'conflito em UnsetEnvironment' "$work/conflict-log"
cmp "$operator.d/99-conflict.conf" "$work/conflict"
[ "$(unit "$upgrade" show -p InvocationID --value)" = "$invocation" ]
cmp "$operator" "$work/operator-unit"
cmp "$operator.d/90-operator.conf" "$work/operator-drop-in"
