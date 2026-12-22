#!/bin/sh
# Manual pre-commit stages for a trusted checkout or a disposable Ubuntu runner.
set -eu
umask 077
unset GH_TOKEN GITHUB_TOKEN ANEETY_FRAMEY_PAT AGENT_CODE_TOOLKIT_PAT
candidate=${TOOLKIT_EXPECT_COMMIT:-}
stage=preparação
label=Validação
work=
failed=

revision_git() {
    env -i HOME="$work/home" PATH=/usr/bin:/bin GIT_CONFIG_NOSYSTEM=1 \
        GIT_NO_REPLACE_OBJECTS=1 GIT_ALLOW_PROTOCOL=file git -C "$root" "$@"
}

run_stage() {
    stage=$1
    shift
    env -i HOME="$home" PATH="$runtime" TMPDIR="$work" LANG=C.UTF-8 \
        UV_CACHE_DIR="$home/uv-cache" timeout -k 10 600 "$@"
}

validate() {
    [ "$#" = 1 ] || return 2
    case "$1" in
        --suite) label=Suíte ;;
        --packages) label=Pacotes ;;
        --installation) label=Instalação ;;
        *) return 2 ;;
    esac
    case "$candidate" in *[!0-9a-f]*) return 2 ;; esac
    [ "${#candidate}" = 40 ] || [ "${#candidate}" = 64 ] || return 2
    root=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd -P) || return 2
    work=$(mktemp -d /tmp/toolkit-candidate.XXXXXXXX) || return 2
    trap 'rm -rf -- "${work:?}"' EXIT
    mkdir "$work/home" "$work/source" || return 2
    home="$work/home"
    runtime=$PATH
    case ":$runtime:" in *::*|*:[!/]*) return 2 ;; esac
    stage=revisão
    [ "$(revision_git rev-parse --verify "HEAD^{commit}")" = "$candidate" ] || return 2
    stage=snapshot
    revision_git ls-tree -rz "$candidate" > "$work/tree" || return 2
    # Export raw objects without checkout filters, export-ignore or a working index.
    env -i HOME="$work/home" PATH=/usr/bin:/bin GIT_CONFIG_NOSYSTEM=1 \
        GIT_NO_REPLACE_OBJECTS=1 GIT_ALLOW_PROTOCOL=file \
        xargs -0 -r sh -ec '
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
        ' snapshot "$root" "$work/source" < "$work/tree" || return 2
    cd "$work/source" || return 2

    if [ "$1" = --suite ]; then
        # lint-shell uses git ls-files. Only this process gets the disposable index.
        stage=índice
        format=$(revision_git rev-parse --show-object-format) || return 2
        run_stage índice git init -q --bare --template= --object-format="$format" "$work/lint.git" || return "$?"
        run_stage índice env GIT_DIR="$work/lint.git" GIT_WORK_TREE="$work/source" \
            git update-index -z --index-info < "$work/tree" || return "$?"
        run_stage ShellCheck env GIT_DIR="$work/lint.git" GIT_WORK_TREE="$work/source" \
            sh .github/scripts/lint-shell.sh || return "$?"
        run_stage testes env RUN_SIMILARITY=1 TOOLKIT_GIT_INTEGRATION=1 \
            sh tests/run.sh > "$work/result" 2>&1 || {
                code=$?
                # Only expose recognized group names and numeric exit codes.
                for item in $(grep -oE '[a-zA-Z0-9-]+\([0-9]{1,3}\)' "$work/result" | head -n 32); do
                    name=${item%(*}
                    case "$name" in
                        sintaxe|similaridade-do-repositorio|ci-do-projeto|politica-nativa|scanner-opcional|pacotes|pre-commit|commit-msg|lint-shell|MANTIS|templates-consumidores|toolkit|instalador-MCP|hooks-MCP|codex-doctor|codex-deployment|workspace-Codex|perfil-restrito|migracao-Framey|gates-Python)
                            failed="$failed $item" ;;
                    esac
                done
                return "$code"
            }
        stage=relatório
        groups=$(sed -n 's/^\[LOG\] \([1-9][0-9]*\) grupos de teste concluídos\..*/\1/p' "$work/result") || return 2
        case "$groups" in ''|*[!0-9]*) return 2 ;; esac
    elif [ "$1" = --packages ]; then
        gate=packages/ts-deploy-sec-mcp
        ts=packages/similarity-typescript
        py=packages/similarity-python
        run_stage dependências-gate npm ci --prefix "$gate" --ignore-scripts --no-audit --no-fund || return "$?"
        run_stage tipos-gate npm run typecheck --prefix "$gate" || return "$?"
        run_stage testes-gate npm test --prefix "$gate" || return "$?"
        run_stage analisador-python uv run --locked --project "$py" python -m unittest discover -s "$py/tests" || return "$?"
        run_stage dependências-ts npm ci --prefix "$ts" --ignore-scripts --no-audit --no-fund || return "$?"
        run_stage testes-ts npm test --prefix "$ts" || return "$?"
        run_stage tipos-ts npm run typecheck --prefix "$ts" || return "$?"
    else
        run_stage pré-requisitos sh install/install.sh check --profile minimal || return "$?"
        run_stage simulação sh install/install.sh install --profile minimal --dry-run --yes \
            --prefix "$work/prefix" || return "$?"
        run_stage inventário sh install/verify.sh --prefix "$work/unused-prefix" || return "$?"
        # Use a fresh home and cache for the actual installation.
        home="$work/clean-home"
        mkdir "$home" || return 2
        prefix="$work/toolkit-prefix"
        run_stage instalação sh install/install.sh install --profile full --agents codex \
            --prefix "$prefix" --yes || return "$?"
        runtime="$prefix/bin:$runtime"
        run_stage integridade python3 install/verify.py --prefix "$prefix" || return "$?"
    fi
    stage=revisão
    [ "$(revision_git rev-parse --verify "HEAD^{commit}")" = "$candidate" ] || return 2
}

rc=0
validate "$@" </dev/null >/dev/null 2>&1 || rc=$?
if [ "$rc" = 0 ]; then
    case "$label" in
        Suíte) printf '[LOG] Lint de shell aprovado e %s grupos de teste concluídos para %s. Próximo passo: registre a revisão e confira os pacotes.\n' "$groups" "$candidate" ;;
        Pacotes) printf '[LOG] Pacotes aprovados para %s. Próximo passo: registre os testes e confira a instalação.\n' "$candidate" ;;
        Instalação) printf '[LOG] Instalação aprovada para %s. Próximo passo: registre a integridade e confira as demais etapas.\n' "$candidate" ;;
    esac
    exit 0
fi
case "$stage" in
    preparação|revisão) advice='confira TOOLKIT_EXPECT_COMMIT, HEAD, PATH e o modo --suite, --packages ou --installation' ;;
    snapshot) advice='confira os objetos Git, links, submódulos, arquivos privados e espaço temporário' ;;
    índice) advice='confira a versão do Git e o formato de objetos do repositório' ;;
    ShellCheck) advice='execute sh .github/scripts/lint-shell.sh no clone descartável da revisão' ;;
    testes|relatório) advice='execute RUN_SIMILARITY=1 TOOLKIT_GIT_INTEGRATION=1 sh tests/run.sh na revisão isolada e confira os grupos' ;;
    inventário|integridade) advice='confira o inventário e os arquivos instalados em uma cópia descartável' ;;
    *) advice='confira as ferramentas, a rede e os locks da etapa e repita a validação do candidato' ;;
esac
printf '[ERRO] %s falhou em %s%s (%s). Próximo passo: %s.\n' "$label" "$stage" "$failed" "$rc" "$advice" >&2
exit "$rc"
