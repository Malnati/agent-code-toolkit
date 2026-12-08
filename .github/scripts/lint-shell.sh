#!/bin/sh
set -eu

if ! command -v shellcheck >/dev/null 2>&1 && [ "$(uname -s)" = Darwin ]; then
    brew install shellcheck
fi
if ! command -v shellcheck >/dev/null 2>&1; then
    printf '%s\n' 'ShellCheck ausente. Próximo passo: instale ShellCheck e repita.' >&2
    exit 1
fi

# Check Git separately so a producer failure cannot be hidden by a pipeline.
files=$(mktemp)
trap 'rm -f -- "$files"' EXIT
git ls-files -z >"$files"
# -0 is supported by both CI platforms; the worker is POSIX sh.
xargs -0 sh -c '
    for file do
        [ -f "$file" ] && [ ! -L "$file" ] || continue
        case "$file" in
            *.sh) ;;
            bin/* | packages/*/run-isolated)
                case "$(head -n 1 <"$file")" in
                    "#!/bin/sh"* | "#!/usr/bin/env sh"* | "#!/bin/bash"* | "#!/usr/bin/env bash"*) ;;
                    *) continue ;;
                esac
                ;;
            *) continue ;;
        esac
        printf "Checking %s\n" "$file"
        shellcheck -s sh -S warning -e SC1091 -- "$file" || exit 255
    done
' lint-shell <"$files" || exit 1
