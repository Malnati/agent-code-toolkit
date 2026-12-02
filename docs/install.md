# Instalacao (macOS e Ubuntu)

Requer Python 3.12+, Node.js 22.18+, npm, uv, curl, tar e unzip.
Use um prefixo de usuario, sem sudo.

```sh
sh install/install.sh check --profile minimal
sh install/install.sh install --profile minimal --yes
sh install/install.sh install --profile full --agents claude,codex --yes
sh install/install.sh doctor
```

Minimal instala analisadores, MANTIS, ls-lint, ast-grep, ruff e basedpyright.
Full tambem registra os MCPs publicos ast-grep e serena. Nenhum servico de
memoria ou componente privado e instalado. Configure MCPs opcionais no arquivo
nativo do agente, fora dos blocos gerenciados pelo toolkit.

Opcoes: `--prefix DIR`, `--profile minimal|full`, `--agents LISTA`, `--dry-run`,
`--yes`. `PREFIX`, `PROFILE` e `AGENTS` fornecem defaults equivalentes.
Reinicie o agente depois de instalar para carregar hooks e MCPs.

```sh
sh install/install.sh install --profile full --dry-run --yes
sh install/install.sh install --profile full --prefix "$HOME/.agent-toolkit" --yes
sh install/install.sh uninstall --yes
```

O guard MANTIS requer `.ls-lint.yml` no repositorio. Prettier/ESLint sao exigidos
apenas quando o projeto declara a configuracao correspondente. JSON invalido
falha fechado: corrija manualmente e repita. A branch `fix/codex-first-install`
preserva hooks externos e configuracoes Codex fora das entradas gerenciadas.

A desinstalacao remove arquivos e entradas gerenciados pelo toolkit. Ferramentas
externas pinadas permanecem no prefixo para preservar outros usos. Backups e
dados externos nao sao removidos.
