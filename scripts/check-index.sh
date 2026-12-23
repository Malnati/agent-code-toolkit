#!/bin/sh
# Verify the effective Git index, including Git's temporary index for --only.
set -eu
umask 077
unset GH_TOKEN GITHUB_TOKEN AGENT_CODE_TOOLKIT_PAT
# Strip any project-specific PAT before invoking tools.
for pat_name in $(/usr/bin/awk 'BEGIN {for (k in ENVIRON) if (k ~ /^[a-zA-Z_][a-zA-Z0-9_]*_PAT$/) print k}'); do
    unset "$pat_name"
done
export LC_ALL=C GIT_NO_REPLACE_OBJECTS=1

check_index() (
    [ "$#" = 0 ] || exit 2
    root=$(git rev-parse --show-toplevel) || exit 2
    cd "$root" || exit 2
    work=$(mktemp -d /tmp/toolkit-index.XXXXXXXX) || exit 2
    trap 'rm -rf -- "${work:?}"' EXIT
    mkdir "$work/names" "$work/blobs" || exit 2
    git ls-files --stage -z > "$work/before" || exit 2
    git ls-files --unmerged -z > "$work/unmerged" || exit 2
    [ ! -s "$work/unmerged" ] || exit 2

    # Check every tracked name, even when a private file predates this commit.
    git ls-files --cached -z > "$work/files" || exit 2
    xargs -0 -r sh -ec '
        for file do
            case "/$file" in
                */.env/*|*/.env.*/*) exit 1 ;;
                */.env.example) ;;
                */.env|*/.env.*) exit 1 ;;
            esac
        done
    ' private < "$work/files" || exit 3

    git diff --cached --no-renames --no-ext-diff --no-abbrev --diff-filter=ACMT \
        --raw -z -- > "$work/changes" || exit 2
    # Without rename detection every record is a metadata/path pair.
    # Read raw blobs by object ID. Do not invoke checkout filters or use local edits.
    xargs -0 -r -n 2 sh -ec '
        [ "$#" = 3 ]
        work=$1 meta=$2 path=$3
        case "$path" in
            ""|/*|*[[:cntrl:]]*) exit 1 ;;
        esac
        case "/$path/" in */../*|*/./*) exit 1 ;; esac
        new=${meta#* }
        case "${new%% *}" in
            100644|100755) ;;
            *) exit 1 ;;
        esac
        ids=${meta% *}
        blob=${ids##* }
        case "$blob" in ""|*[!0-9a-f]*) exit 1 ;; esac
        target="$work/blobs/$blob.txt"
        if [ "$path" = manifest/inventory.json ]; then target="$work/blobs/inventory.txt"; fi
        git cat-file blob "$blob" > "$target"
        name="$work/names/$path"
        mkdir -p -- "${name%/*}"
        : > "$name"
    ' snapshot "$work" < "$work/changes" || exit 4

    git ls-files --stage -- .ls-lint.yml > "$work/policy" || exit 2
    if [ -s "$work/policy" ]; then
        grep -Eq '^100(644|755) [0-9a-f]+ 0[[:space:]]\.ls-lint\.yml$' "$work/policy" || exit 5
        git cat-file blob :.ls-lint.yml > "$work/names/.ls-lint.yml" || exit 5
        [ -s "$work/names/.ls-lint.yml" ] || exit 5
        lint=$(command -v ls-lint) || exit 5
        case "$lint" in /*) ;; *) exit 5 ;; esac
        (cd "$work/names" && env -i HOME="$work" PATH=/usr/bin:/bin timeout 30 "$lint") || exit 5
    fi

    if [ -s "$work/changes" ]; then
        if [ -f "$work/blobs/inventory.txt" ]; then
            python3 -I "$root/scripts/inventory-scan.py" "$work/blobs/inventory.txt" || exit 6
        fi
        scanner="$root/packages/mcp-python-security/.venv/bin/detect-secrets-hook"
        [ -f "$scanner" ] && [ -x "$scanner" ] || exit 6
        (cd "$work/blobs" &&
            env -i HOME="$work" PATH=/usr/bin:/bin LANG=C.UTF-8 PYTHONDONTWRITEBYTECODE=1 \
                timeout 60 find . -type f -exec "$scanner" --no-verify \
                --disable-filter detect_secrets.filters.allowlist.is_line_allowlisted {} +) || exit 6
    fi
    git ls-files --stage -z > "$work/after" || exit 2
    cmp -s "$work/before" "$work/after" || exit 7
)

rc=0
check_index "$@" </dev/null >/dev/null 2>&1 || rc=$?
case "$rc" in
    0) printf '%s\n' '[LOG] Índice validado. Próximo passo: confira a mensagem do commit.'; exit 0 ;;
    3) advice='remova o arquivo privado .env ou .env.* do índice e confira o histórico' ;;
    4) advice='confira os caminhos, links, submódulos e objetos preparados' ;;
    5) advice='confira ls-lint, os nomes alterados e a configuração .ls-lint.yml do índice' ;;
    6) advice='retire possíveis segredos dos arquivos preparados e confira a venv de segurança' ;;
    7) advice='o índice mudou durante a verificação. Revise a seleção e repita o commit' ;;
    *) advice='confira o checkout, conflitos e espaço para arquivos temporários' ;;
esac
printf '[ERRO] Índice recusado (%s). Próximo passo: %s.\n' "$rc" "$advice" >&2
exit "$rc"
