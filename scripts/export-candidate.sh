#!/bin/sh
# Internal helper. Both callers supply a fresh, private temporary directory.
set -euC
umask 077
export GIT_NO_REPLACE_OBJECTS=1 GIT_CONFIG_NOSYSTEM=1 GIT_ALLOW_PROTOCOL=file PATH=/usr/bin:/bin
rc=0
(
    [ "$#" = 2 ] || exit 2
    candidate=$1 work=$2
    case "$candidate" in *[!0-9a-f]*) exit 2 ;; esac
    [ "${#candidate}" = 40 ] || [ "${#candidate}" = 64 ] || exit 2
    case "$work" in /tmp/toolkit-python.*|/tmp/toolkit-candidate.*) ;; *) exit 2 ;; esac
    [ "${work%/*}" = /tmp ] || exit 2
    [ "$(realpath -e "$work")" = "$work" ] || exit 2
    [ "$(stat -c %u:%a "$work")" = "$(id -u):700" ] || exit 2
    root=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd -P) || exit 2
    mkdir "$work/source" || exit 2
    git -C "$root" ls-tree -rz "$candidate" > "$work/tree" || exit 2
    [ -s "$work/tree" ] || exit 2
    # Export raw objects without checkout filters, export-ignore or a working index.
    xargs -0 -r sh -eC -c '
        root=$1 dest=$2
        shift 2
        tab=$(printf "\\t")
        for entry do
            path=${entry#*"$tab"}
            meta=${entry%%"$tab"*}
            case "$meta" in "100644 blob "*|"100755 blob "*) ;; *) exit 1 ;; esac
            case "/$path/" in */../*|*/./*|*/.git/*) exit 1 ;; esac
            case "/$path" in
                */.env/*|*/.env.*/*) exit 1 ;;
                */.env.example) ;;
                */.env|*/.env.*) exit 1 ;;
            esac
            file="$dest/$path"
            mkdir -p -- "${file%/*}"
            git -C "$root" cat-file blob "${meta##* }" > "$file"
            case "$meta" in 100755*) chmod 0700 "$file" ;; esac
        done
    ' snapshot "$root" "$work/source" < "$work/tree" || exit 2
) </dev/null >/dev/null 2>&1 || rc=$?
if [ "$rc" != 0 ]; then
    printf '%s\n' '[ERRO] Exportação recusada. Próximo passo: confira o SHA, objetos, nomes e diretório temporário privado.' >&2
fi
exit "$rc"
