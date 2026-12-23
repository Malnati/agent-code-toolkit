#!/bin/sh
# Test a copy of the effective index. No credentials or live services required.
set -eu
cd "$(dirname "$0")/.."
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
git cat-file blob :manifest/inventory.json > "$work/original"
cp "$work/original" "$work/check"
python3 -I scripts/inventory-scan.py "$work/check"
grep -q '"path": "README.md"' "$work/check"
if grep -q '"sha256":' "$work/check"; then exit 1; fi
for variant in digest duplicate; do
    case "$variant" in
        digest) sed 's/"sha256": "[0-9a-f]*"/"sha256": "invalid"/' "$work/original" > "$work/check" ;;
        duplicate) sed '1a\  "schema_version": 1,' "$work/original" > "$work/check" ;;
    esac
    if python3 -I scripts/inventory-scan.py "$work/check" 2>/dev/null; then exit 1; fi
done
sed 's/"license": "MIT"/"license": "fixture"/' "$work/original" > "$work/check"
python3 -I scripts/inventory-scan.py "$work/check"
grep -q '"license": "fixture"' "$work/check"
