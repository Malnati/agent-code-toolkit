# Arquitetura

## Principio

O toolkit e um **snapshot reproduzivel**, nao a fonte canonica. Alteracoes de
regra, guard ou analisador acontecem no repositorio de governanca; o snapshot e
atualizado por copia seletiva, com commit e SHA-256 registrados em
`manifest/inventory.json`.

```
orca-agent-governance (canonico)
        | copia seletiva (commit c92086e)
        v
agent-code-toolkit (distribuivel)
        | install/install.sh
        v
~/.local/lib/agent-code-toolkit + ~/.local/bin + config dos agentes
```

Terceiros (`ai-memory`, `ast-grep`, `ast-grep-mcp`, `serena`, `genui-kit`,
`ls-lint`, `ruff`, `basedpyright`, `rtk`) entram por **pin + hash**, sem copia
de codigo-fonte. Ver `manifest/sources.lock` e `install/pins.sh`.

## Componentes

### `packages/similarity-python`

Analisador Tree-sitter para Python. Expoe `ast-similarity` via `uv run`.
Gera `summary.md`, `high_similarity.md` (85%–100%), `medium_similarity.md`
(60%–84.9%) e `full_report.json`.

### `packages/similarity-typescript`

Analisador deterministico por Compiler API + AST 3-grams + Jaccard exato.
Node.js 22.18+ executa TypeScript nativamente; a unica dependencia de runtime e
`typescript`, instalada por `npm install --omit=dev` no prefixo.

### `packages/mantis-guard`

- `hook/mantis_repo_guard.py`: guard fail-closed PreToolUse/PostToolUse.
  Ativa-se apenas com `.ls-lint.yml` na raiz ou ancestral. Pre valida caminhos
  em arvore espelho e conteudo Python com `ruff`; pos valida `ruff check`,
  `prettier`, `eslint` e `ast-grep scan`. Ferramentas TypeScript so entram
  quando o projeto declara a configuracao.
- `scripts/mantis_init_repo.py`: scaffolding `--template python|typescript`.
- `templates/mantis-python`: topologia MANTIS, `.ls-lint.yml`, `pyproject.toml`,
  regras ast-grep, skill de exemplo.
- `templates/mantis-typescript`: `ls-lint` + ESLint flat config + Prettier +
  `tsconfig` estrito + regras ast-grep + teste de exemplo.

### `packages/agent-rules`

Trechos Markdown e alvos por motor para as regras de similaridade, ast-grep e
genui. Sao a fonte do bloco de regras instalado nos arquivos de instrucao.

### `packages/config-base`

`.ls-lint.yml` e `pyproject.toml` de referencia para repositorios novos.

## Fluxo do instalador

1. `check` — valida SO, Python, Node, npm, uv, `curl`, `tar`, `unzip`; mostra o
   plano. Falha sem alterar nada.
2. `install`:
   1. copia `packages/*` para `<prefix>/lib/agent-code-toolkit`;
   2. copia `bin/*` para `<prefix>/bin` com modo 0755;
   3. copia `manifest/`, `install/` e `scripts/` para `<prefix>/share`;
   4. baixa/verifica `ls-lint` e `ast-grep`; instala `ruff`, `basedpyright`
      (e `ai-memory` em `memory`/`full`) via `uv tool` no prefixo;
   5. instala dependencias Node do analisador TS;
   6. liga hooks/MCP do ai-memory via `ai-memory install-hooks/install-mcp`;
   7. renderiza MANTIS, regras e MCP por motor;
   8. instala o servico de usuario do ai-memory;
   9. verifica hashes da instalacao.
3. `doctor` — confere instalacao, drift de origem, configuracao gerenciada e
   estado do servico.
4. `upgrade` — reaplica o passo 2 sobre a instalacao existente.
5. `uninstall` — remove apenas entradas gerenciadas, binarios do toolkit, lib e
   share do toolkit. Ferramentas externas pinadas e dados do ai-memory
   permanecem intactos para nao afetar outros usos do prefixo.

## Fail-closed

- JSON de configuracao invalido: erro com `Proximo passo`, arquivo preservado.
- Binario exigido ausente (ex.: `prettier` em repo que declara Prettier):
  bloqueio com instrucao de instalacao.
- Checksum divergente: download descartado, instalacao interrompida.
- Prefixo inseguro (`/`, `$HOME`): recusado.
- Caminho proibido no inventario (`.env`, chave, banco, sessao, cache):
  `build-inventory.py` falha.

## Limites deliberados

- O toolkit nao versiona governanca global nem segredos.
- O toolkit nao altera politicas de comunicacao, permissao ou integridade.
- Drift nunca bloqueia: apenas avisa, porque a origem canonica pode evoluir
  legitimamente antes do proximo snapshot.
