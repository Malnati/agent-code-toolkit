#!/bin/sh
set -eu

if ! command -v shellcheck >/dev/null 2>&1; then
    printf '%s\n' '[ERRO] ShellCheck ausente. Próximo passo: instale ShellCheck e repita.' >&2
    exit 1
fi

# Check Git separately so a producer failure cannot be hidden by a pipeline.
files=$(mktemp 2>/dev/null) || {
    printf '%s\n' '[ERRO] Lista temporária indisponível. Próximo passo: confira espaço e permissões em TMPDIR.' >&2
    exit 1
}
trap 'rm -f -- "$files"' EXIT
git ls-files -z >"$files" 2>/dev/null || {
    code=$?
    printf '[ERRO] Git não listou os arquivos (%s). Próximo passo: confira o checkout e o índice.\n' "$code" >&2
    exit "$code"
}
# Keep NUL separators so spaces and line breaks in names survive.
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
        shellcheck -s sh -S warning -e SC1091 -- "$file" || exit 255
    done
' lint-shell <"$files" >/dev/null 2>&1 || {
    printf '%s\n' '[ERRO] Lint de shell reprovado. Próximo passo: execute shellcheck -s sh -S warning -e SC1091 nos scripts alterados.' >&2
    exit 1
}
printf '%s\n' '[LOG] Lint de shell aprovado. Próximo passo: execute sh tests/run.sh.'
