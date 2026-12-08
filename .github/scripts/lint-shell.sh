#!/usr/bin/env bash
set -euo pipefail

if ! command -v shellcheck >/dev/null 2>&1 && [ "$(uname -s)" = Darwin ]; then
    brew install shellcheck
fi
if ! command -v shellcheck >/dev/null 2>&1; then
    echo "shellcheck não encontrado no runner" >&2
    exit 1
fi

git ls-files -z | while IFS= read -r -d '' file; do
    [ -f "$file" ] && [ ! -L "$file" ] || continue
    case "$file" in
        *.sh) ;;
        bin/* | packages/*/run-isolated)
            case "$(head -n 1 "$file")" in
                '#!/bin/sh'* | '#!/usr/bin/env sh'* | '#!/bin/bash'* | '#!/usr/bin/env bash'*) ;;
                *) continue ;;
            esac
            ;;
        *) continue ;;
    esac
    echo "Checking $file"
    shellcheck -S warning -e SC1091 -- "$file"
done
