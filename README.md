# agent-code-toolkit

Toolkit para desenvolvimento no Codex Cloud e em VPS Ubuntu.
Centraliza em `~/.codex` e `~/.local` quatro capacidades.

1. **Similaridade estrutural** — analisadores deterministas de AST para Python
   (Tree-sitter) e TypeScript/TSX (Compiler API), com relatórios de duplicidade.
2. **MANTIS** — guardrail fail-closed de nomes, lint e formato para Python e
   TypeScript, com templates de repositório e inicializador.
3. **MCP estrutural** — `ast-grep` e `serena` registrados para o Codex.
4. **Segurança Python offline** — MCP stdio para SAST, detecção de segredos e
   auditoria de dependências com banco local.

Este repositório é a fonte dos componentes próprios, publicados sob
[MIT](LICENSE). Dependências externas conservam suas licenças; veja
[avisos de terceiros](THIRD_PARTY_NOTICES.md). A instalação e o inventário
funcionam sem outros clones.

Para testar o Codex em Ubuntu 24.04 com Docker rootless e os checkouts do
Framey montados no Cloud, consulte o [laboratório de integração](lab/README.md).
Com a imagem completa em execução, `make lab-validate` testa o
[controle externo pelo Codex Cloud](lab/README.md#controle-externo-pelo-codex-cloud)
com hooks MANTIS e consultas reais aos MCPs ast-grep e Serena.

Veja o [plano de migração para Git hooks e desenvolvimento na VPS](docs/plano-git-hooks-codex-vps-development.md)
e o [upgrade de usuário sem APT](docs/install.md#upgrade-da-conta-sem-apt).

## Instalação rápida

Pré-requisitos: Python 3.12+, Node.js 22.18+, npm, `curl`, `tar`, `unzip` e
[uv](https://docs.astral.sh/uv/). Sem `sudo`.

```sh
git clone https://github.com/Malnati/agent-code-toolkit.git
cd agent-code-toolkit
sh install/install.sh check --profile minimal
sh install/install.sh install --profile full --agents codex --yes
sh install/install.sh doctor
sh install/install.sh mcp list
```

Perfis:

| Perfil | Conteúdo |
| --- | --- |
| `minimal` | Similaridade Python/TS, MANTIS Python/TS, `ls-lint`, `ast-grep`, `ruff`, `basedpyright` |
| `full` | `minimal` + MCP `ast-grep` e `serena` |

Comandos: `check`, `install`, `doctor`, `upgrade`, `uninstall`. Opções
principais: `--prefix`, `--profile`, `--agents codex`, `--dry-run`, `--yes`.
Em servidores Ubuntu, use `--deployment codex-vps-development` para instalar a
[política de desenvolvimento](AGENTS.md#política-operacional-de-desenvolvimento)
com suporte a Codex Cloud, checkouts autorizados e conector GitHub. Esse perfil
mantém os hooks restritos de `codex-vps`. Veja como
[instalar e atualizar a VPS](docs/install.md#codex-em-servidor-ubuntu-vps).

Para instalar a CI em um projeto GitHub, use `install --repo DIR` e simule com
`--dry-run`. O toolkit identifica os componentes Python, Django, TypeScript e
single-spa e gera um workflow versionado para pushes e pull requests.
`upgrade --repo DIR` recalcula os checks e preserva workflows editados.
[Instalação e regras de atualização](docs/install.md#ci-nos-projetos-github)

## Uso diário

```sh
# duplicidade estrutural
analyze-similarity --target . --output-dir .report/similarity
analyze-similarity --lang ts --target . --output-dir .report/ts-similarity

# scaffolding MANTIS
mantis-init . --template python
mantis-init . --template typescript

# bateria de validação do repositório atual
code-check .
```

`analyze-similarity` resolve os pacotes no layout de repositório
(`<repo>/packages`) ou no layout instalado (`<prefix>/lib/agent-code-toolkit`).

## Clonar um projeto com pre-push

Para um clone confiável independente, `mantis-init --local-pre-push plan .`
simula a instalação do pre-push Python sem gerar workflows nem alterar
o Git global. Veja [instalação, diagnóstico e remoção por clone](docs/install.md#instalação-local-isolada-por-clone).
O modo local mantém os workflows existentes e valida a árvore de trabalho.

O `mantis-init` cria `.githooks/pre-push` nos templates `python` e `typescript`.
Depois que o projeto versionar o executável, use o comando abaixo **somente
para repositórios confiáveis**. Ele ativa todos os hooks de `.githooks`
nesse clone.

```sh
git clone -c core.hooksPath=.githooks https://github.com/organizacao/projeto.git
```

O Git comum não ativa hooks versionados ao clonar. O comando acima configura
o Git localmente. Instale o perfil `minimal` e as dependências do projeto antes
do primeiro push. O hook executa `code-check .` e bloqueia o envio se alguma
verificação falhar ou faltar uma ferramenta necessária.

Consulte [a preparação do projeto, os clones existentes e a CI](docs/install.md#pre-push-do-projeto).

## O que é instalado

```
~/.local/
  bin/        analyze-similarity, ast-similarity, ts-ast-similarity,
              mantis-init, mantis-guard, code-check, toolkit-doctor,
              ls-lint, ast-grep, ruff...
  lib/agent-code-toolkit/
              similarity-python/, similarity-typescript/, mantis-guard/,
              agent-rules/, config-base/, mcp-python-security/
  share/agent-code-toolkit/
              manifest/, install/, scripts/, state/
```

Configuração do Codex: hooks MANTIS, bloco de regras em `AGENTS.md` e (perfil
`full`) MCP em `config.toml`. Ver [docs/agents.md](docs/agents.md).

Veja [entradas, saídas e produtos dos 18 recursos próprios](docs/inventory.md#inventário-funcional-de-mcp)
e [como registrar apenas os MCPs escolhidos](docs/install.md#instalação-só-de-mcp).

## Garantias

- Sem `sudo` na instalação portátil; prefixo padrão `~/.local`.
- Escrita idempotente com marcadores e backup datado de cada arquivo alterado.
- JSON/TOML inválido falha fechado; nada é sobrescrito silenciosamente.
- Downloads externos são pinados e verificados por SHA-256.
- `doctor` compara hashes da instalação e avisa sobre drift da origem canônica
  sem bloquear.
- O guard MANTIS só age em repositórios opt-in com `.ls-lint.yml`.

## Documentação

- [Arquitetura e fluxo](docs/architecture.md)
- [Verificação offline de releases via MCP](docs/deploy-sec-mcp.md)
- [Instalação para Codex Cloud e VPS Ubuntu](docs/install.md)
- [Integração com o Codex](docs/agents.md)
- [Inventário e drift](docs/inventory.md)
- [Pins e atualização](docs/pinning.md)
- [Fontes dos componentes](docs/sources.md)

## Validação

```sh
sh tests/run.sh
sh install/verify.sh
```

Durante a migração para Git hooks, a suíte roda em `ubuntu-latest` com
`RUN_SIMILARITY=1`. O teste do instalador usa Ubuntu 24.04 descartável.
Provisione ShellCheck antes de rodar `sh .github/scripts/lint-shell.sh`.

## Gate offline de releases TypeScript

[Servidor MCP dedicado e integração com CI](docs/ts-deploy-sec-mcp.md):
triagem por stdio, scanners em Podman isolado e decisão de promoção separada.

## Segurança Python offline

Use `scan_python_snippet` antes de gravar Python e `scan_python_file` após editar.
A CI e o hook local usam `sh scripts/check-python-security.sh`. Em Linux
preparado, use `sh scripts/check-python-security.sh --offline-ci` para
executar ShellCheck, pytest e a auditoria Python do HEAD sem rede.
Acrescente `--expect-commit "$SHA_CANDIDATO"` para exigir a revisão selecionada.
Consulte a
[preparação e o registro do MCP](docs/python-security.md).

Para projetos existentes, `mantis-init . --profile adapt-existing --template react`
aplica a política de nomes de componentes e arquivos auxiliares React/TypeScript.
Os templates `django` e `docs` atendem serviços com migrações numeradas e
repositórios documentais. Revise a política do consumidor e valide com
`code-check .`. Os três perfis dispensam uma árvore de diretórios obrigatória.

Use `sh install/install.sh install --profile full --agents codex --repo CAMINHO --yes`
para instalar e identificar o perfil do checkout. A seleção examina os nomes e
extensões dos fontes: Django, React/TSX, Python com JavaScript, automação Python
com shell, Python, TypeScript, runbooks RB e documentação, nessa ordem. Um alvo
indeterminado exige `--template NOME`. Para conferir a seleção antes de aplicar,
use `mantis-init CAMINHO --template auto --profile adapt-existing --dry-run`.
A reaplicação preserva políticas locais. Em GitHub Actions Linux x64, use
`.github/actions/mantis` desta distribuição fixada por SHA, após preparar no
PATH os linters declarados pelo consumidor.
