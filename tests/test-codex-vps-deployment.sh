#!/bin/sh
# Runs as root in the disposable Ubuntu 24.04 CI VM.
set -eu

work=$1
fresh=toolkit-fresh
deployment=codex-vps

as_user() {
    user=$1
    shift
    runuser -u "$user" -- env HOME="/home/$user" "$@"
}

plan() {
    source=$1 action=$2 account=$3
    shift 3
    sh "$source/install/install.sh" "$action" --deployment "$deployment" --target-user "$account" --dry-run "$@" >"$work/plan"
    sed -n '/^{/,$p' "$work/plan" | jq -er '.sha256 | select(test("^[a-f0-9]{64}$"))'
}

apply() {
    source=$1 action=$2 account=$3
    shift 3
    approval=$(plan "$source" "$action" "$account" "$@")
    sh "$source/install/install.sh" "$action" --deployment "$deployment" --target-user "$account" --yes --approve-deps "$approval" "$@"
}

useradd --create-home "$fresh"
fresh_home="/home/$fresh"
prefix="$fresh_home/.local/agent-code-toolkit"
workspaces="$fresh_home/workspaces"
checkout="$workspaces/sample-repo"
as_user "$fresh" mkdir -p "$checkout/docs/team/draft"
as_user "$fresh" git -C "$checkout" init -q
as_user "$fresh" git -C "$checkout" remote add origin https://github.com/example-org/sample-repo.git
as_user "$fresh" sh -c 'printf "ls:\n  .md: kebab-case\n" >"$1/.ls-lint.yml" && touch "$1/docs/team/draft/good-name.md"' sh "$checkout"
as_user "$fresh" git -C "$checkout" add -- .
as_user "$fresh" git -C "$checkout" -c user.name=Fixture -c user.email=fixture@example.com commit -qm fixture

plan "$work/current" install "$fresh" --workspace-root "$workspaces"
grep -F "Raiz de workspaces '$workspaces'" "$work/plan"
[ ! -e "$prefix" ]

apply "$work/current" install "$fresh" --workspace-root "$workspaces"
config="$prefix/share/agent-code-toolkit/state/workspace-root"
[ "$(cat "$config")" = "$workspaces" ]
[ -f "$fresh_home/.codex/.ls-lint.yml" ]
[ -f "$fresh_home/.codex/AGENTS.md" ]
[ -f "$fresh_home/.codex/hooks.json" ]
[ -f "$fresh_home/.codex/config.toml" ]

rules="$fresh_home/.codex/AGENTS.md"
profile="$prefix/share/agent-code-toolkit/state/codex-deployment"
[ "$(cat "$profile")" = codex-vps ]
if grep -F 'Draft Pull Request' "$rules"; then exit 1; fi
deployment=codex-vps-development
apply "$work/current" upgrade "$fresh"
[ "$(cat "$profile")" = "$deployment" ]
grep -F 'Draft Pull Request' "$rules"
grep -Fq 'Codex Cloud' "$rules"
grep -Fq 'commit, push e pull request sem aprovação prévia' "$rules"
grep -Fq 'aprovação integral é exigida somente para o merge' "$rules"
[ "$(cat "$config")" = "$workspaces" ]

# Exercise the real upgrade with the target account and no system provisioning.
approval=$(plan "$work/current" upgrade "$fresh")
as_user "$fresh" sh "$work/current/install/install.sh" upgrade --deployment "$deployment" \
    --target-user "$fresh" --user-only --yes --approve-deps "$approval" >"$work/user-upgrade" 2>&1
grep -q 'Próximo passo:' "$work/user-upgrade"
grep -qF 'Draft Pull Request' "$rules"
[ "$(cat "$config")" = "$workspaces" ]
if as_user "$fresh" sh "$work/current/install/install.sh" upgrade --deployment "$deployment" \
    --target-user "$fresh" --user-only --yes --approve-deps invalid >"$work/user-bad" 2>&1; then exit 1; fi
if sh "$work/current/install/install.sh" upgrade --deployment "$deployment" \
    --target-user "$fresh" --user-only --dry-run >"$work/root-bad" 2>&1; then exit 1; fi
[ "$(cat "$config")" = "$workspaces" ]

doctor="$prefix/bin/toolkit-doctor"
index_before=$(sha256sum "$checkout/.git/index")
as_user "$fresh" "$doctor" --workspace example-orgg/sample-repo --path docs/team/draft >"$work/workspace-doctor"
grep -F 'candidato example-org/sample-repo' "$work/workspace-doctor"
grep -F 'validado, sem alterações necessárias' "$work/workspace-doctor"
[ "$(sha256sum "$checkout/.git/index")" = "$index_before" ]
[ -z "$(as_user "$fresh" git -C "$checkout" status --porcelain)" ]

as_user "$fresh" touch "$checkout/docs/team/draft/Invalid_Name.md"
status=0
as_user "$fresh" "$doctor" --workspace example-org/sample-repo --path docs/team/draft >"$work/workspace-doctor" || status=$?
[ "$status" = 1 ]
grep -F 'docs/team/draft/Invalid_Name.md' "$work/workspace-doctor"
as_user "$fresh" rm "$checkout/docs/team/draft/Invalid_Name.md"

as_user "$fresh" env PATH="$prefix/bin:/usr/bin:/bin" "$doctor" >"$work/doctor"
grep -F 'Hooks restritos PreToolUse, PostToolUse e Stop ativos.' "$work/doctor"
grep -F 'MCP ast-grep pronto.' "$work/doctor"
grep -F 'MCP serena pronto.' "$work/doctor"
grep -F 'Política verificada para codex-vps-development.' "$work/doctor"

hook() {
    jq -nc --arg cwd "$fresh_home" --arg cmd "$1" \
        '{cwd: $cwd, tool_name: "Bash", tool_input: {cmd: $cmd}}' |
        as_user "$fresh" env PATH="$prefix/bin:/usr/bin:/bin" "$prefix/bin/mantis-guard" \
            --phase pre --format codex --restricted-shell "$doctor"
}

hook "$doctor" | jq -e '. == {}'
hook "$doctor --workspace example-org/sample-repo --path docs/team/draft" | jq -e '. == {}'
for blocked in \
    "$doctor --workspace example-org/sample-repo --path docs/team/draft --extra" \
    "$doctor --workspace example-org/sample-repo --path docs/team/draft && true" \
    "systemctl --user status example.service"; do
    hook "$blocked" | jq -e '.hookSpecificOutput.permissionDecision == "deny"'
done

# Install CI in the selected checkout with the same unprivileged path used for upgrades.
as_user "$fresh" sh "$work/current/install/install.sh" install --deployment codex-vps \
    --target-user "$fresh" --repo "$checkout" --yes
installed_workflow="$checkout/.github/workflows/agent-code-toolkit-v0.1.1.yml"
test -f "$installed_workflow"
as_user "$fresh" sh -c 'printf "# site edit\n" >> "$1"' sh "$installed_workflow"
as_user "$fresh" sh "$work/current/install/install.sh" upgrade --deployment "$deployment" \
    --target-user "$fresh" --repo "$checkout" --yes
cmp "$work/current/install/ci/workflows/agent-code-toolkit-v0.1.1.yml" "$installed_workflow"
grep -F '# site edit' "$checkout/.github/workflows/agent-code-toolkit-v0.1.1-custom.yml"
[ "$(cat "$profile")" = "$deployment" ]

# Opt-in only. Verify a real Codex registry, isolated Python environment and doctor.
setup="$work/current/scripts/setup-python-mcp.sh"
if [ ! -f "$setup" ]; then
    printf '%s\n' '[ERRO] Registro opcional ausente. Próximo passo: disponibilize setup-python-mcp.sh.' >&2
    exit 71
fi
before=$(sha256sum "$fresh_home/.codex/hooks.json" "$rules")
as_user "$fresh" sh "$setup" --install
as_user "$fresh" sh "$setup" --check
as_user "$fresh" sh "$setup" --install
[ "$before" = "$(sha256sum "$fresh_home/.codex/hooks.json" "$rules")" ]
as_user "$fresh" env PATH="$prefix/bin:/usr/bin:/bin" "$doctor" >"$work/scanner-doctor"
as_user "$fresh" "$prefix/bin/codex" mcp remove mcp-python-security >/dev/null 2>&1
if as_user "$fresh" sh "$setup" --check >"$work/no-scanner" 2>&1; then exit 1; fi
grep -q 'Próximo passo:' "$work/no-scanner"

# Exercise the installed diagnostic with a damaged policy on this disposable VM.
as_user "$fresh" sed -i 's/Codex Cloud/PRIVATE_FIXTURE/' "$rules"
status=0
as_user "$fresh" env PATH="$prefix/bin:/usr/bin:/bin" "$doctor" >"$work/drift" 2>&1 || status=$?
[ "$status" = 1 ]
grep -F 'Política de deployment inválida' "$work/drift"
if grep -q 'PRIVATE_FIXTURE' "$work/drift"; then exit 1; fi
