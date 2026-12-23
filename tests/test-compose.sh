#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
export TOOLKIT_WORKSPACE="$PWD"
for manifest in compose.yaml lab/compose.test.yaml; do
    docker compose -f "$manifest" config --format json | jq -e '
        .services.toolkit | .user == "1000:1000" and
        .cap_drop == ["ALL"] and (.security_opt | index("no-new-privileges:true") != null) and
        (.privileged != true) and (.ports == null) and
        ([.volumes[].target | startswith("/srv/workspaces") ] | all) and
        ((.environment // {} | keys | map(test("PAT|GITHUB|API_KEY"))) | any | not)' >/dev/null
done
unset TOOLKIT_WORKSPACE
if docker compose -f compose.yaml config -q 2>/dev/null; then exit 1; fi
docker compose -f lab/compose.test.yaml config --format json | jq -e '
    .services.toolkit | .network_mode == "none" and (.volumes | length == 1 and all(.read_only and .target == "/srv/workspaces/agent-code-toolkit"))' >/dev/null

work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
export PATH="$work:$PATH" EVENTS="$work/events"
cat > "$work/podman" <<'MOCK'
#!/bin/sh
set -eu
test -z "${GITHUB_PAT-}${AGENT_CODE_TOOLKIT_PAT-}${EXAMPLE_TEAM_PAT-}"
case "$*" in
    "compose version") step=provider ;;
    "compose "*build*) case "$*" in *" up "*) step=start ;; *) step=build ;; esac ;;
    "compose "*toolkit-doctor) step=doctor ;;
    "image inspect "*) step=image ;;
    "run "*) step=run ;;
    "exec "*toolkit-doctor) step=doctor ;;
    "build "*) step=build ;;
    *) exit 8 ;;
esac
echo "$step" >> "$EVENTS"
if [ "${STOP-}" = "$step" ]; then exit 9; fi
MOCK
chmod +x "$work/podman"
export TOOLKIT_ENGINE=podman TOOLKIT_WORKSPACE="$work"
check_install() {
    : > "$EVENTS"
    rc=0
    sh distribution/install.sh "$1" >/dev/null 2>&1 || rc=$?
    test "$rc" = "$2" && test "$(paste -sd, "$EVENTS")" = "$3" || exit 1
}
check_install --build 0 provider,build,start,doctor
STOP=build check_install --build 9 provider,build
STOP=start check_install --build 9 provider,build,start
check_install --prebuilt 0 provider,image,start,doctor
STOP=image check_install --prebuilt 9 provider,image
STOP=doctor check_install --prebuilt 9 provider,image,start,doctor
TOOLKIT_WORKSPACE=/ check_install --build 2 ''
TOOLKIT_ENGINE=bogus check_install --build 2 ''
STOP=provider check_install --prebuilt 0 provider,image,run,doctor
STOP=provider check_install --build 0 provider,build,run,doctor
