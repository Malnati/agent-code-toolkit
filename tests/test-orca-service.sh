#!/bin/sh
set -eu

root=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd)
work=$(mktemp -d)
work=$(CDPATH='' cd -- "$work" && pwd -P)
trap 'rm -rf -- "${work:?}"' EXIT
HOME="$work/home"
SCRIPT_DIR="$root/install"
PREFIX="$HOME/prefix with space"
unit="$HOME/.config/systemd/user/orca-serve.service"
dropin="$unit.d/10-agent-code-toolkit.conf"
legacy="$unit.d/99-agent-code-toolkit-path.conf"
mkdir -p "$work/bin" "$unit.d"
export HOME PREFIX
events="$work/events"
export events
PATH="$work/bin:$PATH"
export PATH

cat >"$work/bin/systemctl" <<'MOCK'
#!/bin/sh
set -eu
[ "$1" = --user ]
shift
printf '%s\n' "$1" >>"$events"
case "$1" in
    show-environment) exit 1 ;;
    *) exit 90 ;;
esac
MOCK
# The host remains untouched: only these installer-side probes are mocked.
printf '#!/bin/sh\nprintf "%%s\\n" "${fixture_os:-Linux}"\n' >"$work/bin/uname"
printf '#!/bin/sh\nprintf "%%s\\n" "${fixture_uid:-1001}"\n' >"$work/bin/id"
chmod +x "$work/bin/systemctl" "$work/bin/uname" "$work/bin/id"
export fixture_os fixture_uid

run() {
    : >"$events"
    status=0
    sh -ec '. "$1/lib/common.sh"; . "$1/lib/codex-orca.sh"; SCRIPT_DIR="$1"; configure_orca_systemd_path' sh "$SCRIPT_DIR" \
        >"$work/output" 2>&1 || status=$?
    if [ "$status" != "$1" ]; then
        cat "$work/output" >&2
        return 1
    fi
    shift
    [ "$(cat "$events")" = "$(printf '%s\n' "$@")" ]
}

run 0
[ ! -e "$dropin" ]
printf '[Service]\nExecStart=/usr/bin/true\n' >"$unit"
fixture_os=Darwin
run 0
[ ! -e "$dropin" ]
fixture_os=Linux
fixture_uid=0
run 0
[ ! -e "$dropin" ]
fixture_uid=1001
printf '[Service]\nEnvironment="PATH=%s/bin:/usr/bin:/bin"\n' "$PREFIX" >"$legacy"
run 0 show-environment
grep -F 'ativação pendente' "$work/output" >/dev/null
[ ! -e "$legacy" ]
grep -Fx "Environment=\"AGENT_CODE_TOOLKIT_PREFIX=$PREFIX\"" "$dropin" >/dev/null
grep -Fx "Environment=\"PATH=$PREFIX/bin:$HOME/.local/bin:$HOME/.npm-global/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin\"" "$dropin" >/dev/null
ln "$dropin" "$work/first"
run 0 show-environment
[ "$dropin" -ef "$work/first" ]
printf '# manually maintained\n[Service]\nEnvironment="PATH=%s/bin:/usr/bin"\n' "$PREFIX" >"$legacy"
cp "$legacy" "$work/manual"
run 1 show-environment
cmp "$legacy" "$work/manual"
cmp "$unit" - <<'UNIT'
[Service]
ExecStart=/usr/bin/true
UNIT
