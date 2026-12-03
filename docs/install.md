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

## Instalação só de MCP

```sh
sh install/install.sh mcp list
sh install/install.sh mcp install --agents cursor,claude --servers ast-grep,serena --dry-run
sh install/install.sh mcp install --agents cursor,claude --servers ast-grep,serena --yes
sh install/install.sh mcp doctor --agents cursor,claude --servers ast-grep,serena
sh install/install.sh mcp uninstall --agents cursor,claude --servers ast-grep,serena --yes
```

Sem `--yes`, nenhuma operação de escrita é aplicada. O escopo padrão é o
checkout Git atual; use `--repo /caminho/do/checkout` para escolher outro ou
`--scope user` para instalar no perfil do usuário. Não há confirmação
interativa. Em caso de conflito, preserve a entrada manual; o instalador não
a assume como sua, mesmo se veio de uma versão sem registro de propriedade.

### Gates próprios (opt-in)

Instale antes o toolkit em um prefixo confiável fora do checkout e prepare um
arquivo privado **0600** fora dele. Inclua `image` (referência OCI aprovada por
digest) e os caminhos absolutos `release`, `policy`, `databases` e `artifacts`,
todos independentes. Use um snapshot aprovado e um diretório de artefatos
**0700**. Veja os pré-requisitos de cada gate no [inventário](inventory.md).

```sh
sh install/install.sh mcp install --agents cursor --servers py-deploy-sec-mcp \
  --gate-config /caminho/privado/py-gate.json --dry-run
```

Depois de revisar, substitua `--dry-run` por `--yes`. O registro não inicia
nem baixa a imagem. Ao abrir o servidor, o lançador verifica Podman rootless
e o digest já presente, cria um diretório privado por execução e chama o
lançador isolado. O `doctor` confere o registro, não prova execução real e
não autoriza promoção.
