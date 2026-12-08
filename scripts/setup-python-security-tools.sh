#!/bin/sh
# Online provisioning only. Bring the resulting directory and DB to offline hosts.
set -eu

root=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd)
: "${PYTHON_SECURITY_TOOL_DIR:?Defina um diretório absoluto para os binários}"
: "${OFFLINE_CACHE_DIR:?Defina um diretório absoluto para o banco Trivy}"
case "$PYTHON_SECURITY_TOOL_DIR:$OFFLINE_CACHE_DIR" in
    /*:/*) ;;
    *) echo "Use caminhos absolutos." >&2; exit 2 ;;
esac
. "$root/install/lib/common.sh"
. "$root/install/pins.sh"
. "$root/install/lib/tools.sh"

mkdir -p "$PYTHON_SECURITY_TOOL_DIR" "$OFFLINE_CACHE_DIR"
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
target=$(AST_GREP_TARGET)
[ -n "$target" ] || die "Plataforma sem binário ast-grep."
download_verify "https://github.com/ast-grep/ast-grep/releases/download/$AST_GREP_VERSION/app-$target.zip" \
    "$work/ast-grep.zip" "$(AST_GREP_SHA)"
unzip -q "$work/ast-grep.zip" -d "$work/ast-grep"
install -m 0755 "$(find "$work/ast-grep" -type f -name ast-grep | head -n 1)" "$PYTHON_SECURITY_TOOL_DIR/ast-grep"

case "$(platform_id)" in
    linux-amd64) platform=Linux-64bit; sum=$TRIVY_SHA_LINUX_AMD64 ;;
    linux-arm64) platform=Linux-ARM64; sum=$TRIVY_SHA_LINUX_ARM64 ;;
    darwin-amd64) platform=macOS-64bit; sum=$TRIVY_SHA_DARWIN_AMD64 ;;
    darwin-arm64) platform=macOS-ARM64; sum=$TRIVY_SHA_DARWIN_ARM64 ;;
    *) die "Plataforma sem binário Trivy." ;;
esac
asset="trivy_${TRIVY_VERSION}_$platform.tar.gz"
download_verify "https://github.com/aquasecurity/trivy/releases/download/v$TRIVY_VERSION/$asset" "$work/$asset" "$sum"
tar -xzf "$work/$asset" -C "$work" trivy
install -m 0755 "$work/trivy" "$PYTHON_SECURITY_TOOL_DIR/trivy"
"$PYTHON_SECURITY_TOOL_DIR/trivy" --cache-dir "$OFFLINE_CACHE_DIR" image \
    --download-db-only --skip-java-db-update --disable-telemetry --skip-version-check --no-progress
