# Busca estrutural de código pelo servidor MCP ast-grep (regra permanente)

Vale para todo agente desta máquina, em qualquer projeto e por qualquer motor.
Sem exceção para o motor que lê esta regra.

## A obrigação

**Procurar ou conferir estrutura de código passa pelo servidor MCP `ast-grep`**,
nunca por busca textual nem por outra ferramenta de busca estrutural. As quatro
ferramentas:

| ferramenta | quando |
| --- | --- |
| `mcp__ast-grep__find_code` | padrão simples, um nó de AST por resultado |
| `mcp__ast-grep__find_code_by_rule` | regra YAML, para composição e restrição |
| `mcp__ast-grep__dump_syntax_tree` | descobrir o `kind` certo e depurar padrão |
| `mcp__ast-grep__test_match_code_rule` | provar que a regra casa o que se quer |

É busca estrutural: achar uma definição, uma chamada, uma assinatura, um
decorador, uma classe que herda de outra, um `import` de um módulo, uma forma
sintática qualquer, e toda reescrita guiada por essa forma. A busca textual
devolve linha; o AST devolve o nó, com os limites certos e sem casar comentário,
string nem nome parecido.

## O que é bloqueado, e só isso

O gate `ast_grep_mcp_mandatory_gate.py` nega duas faixas, ambas sem
ambiguidade:

1. **Ferramenta de linha de comando que faz o mesmo trabalho:** `ast-grep`,
   `sg`, `semgrep`, `comby`, `grit`, `gritql`, `ruleguard` e
   `tree-sitter query`. Rodar qualquer uma no shell troca o caminho obrigatório
   por um paralelo. `--version` e `--help` seguem liberados, porque não buscam
   nada.
2. **Padrão do ast-grep dentro de busca textual:** `$$$` é metassintaxe do
   ast-grep e não tem uso legítimo em shell, onde `$$` já é o PID. Quem escreve
   `grep '$$$ARGS'` está fazendo busca estrutural com a ferramenta errada.

O gate lê o comando pelo parser compartilhado `shell_invocations`, então
embrulho não esconde nada: `rtk ast-grep`, `sudo ast-grep` e
`/opt/homebrew/bin/ast-grep` são tratados como `ast-grep`.

## O que não é bloqueado, e por quê

**Busca textual literal continua liberada.** `grep -rn TODO`, procurar uma
constante, uma chave de configuração, uma linha de log, um nome de arquivo:
é trabalho textual legítimo e constante. Um gate que negasse isso inviabilizaria
a máquina sem ganho, e inviabilizaria os próprios gates.

**Metavariável de um único `$NOME` também não bloqueia**, porque é
indistinguível de variável de shell: `grep "$PADRAO" arquivo` é idioma comum.
Bloquear ali trocaria uma escolha de ferramenta por uma quebra de uso corrente.

**Instalar e subir o servidor continua liberado.** `brew install ast-grep` e
`uvx --from git+... ast-grep-server` carregam o nome no texto do comando sem
serem busca estrutural; o gate decide pelo executável da invocação, não por
substring, senão impediria instalar e subir o servidor que ele exige.

Nessa faixa cinzenta a regra atua como lembrete no evento de prompt, não como
negativa. **Lembrete não é permissão:** escolher busca textual para trabalho
estrutural segue sendo descumprimento desta regra, mesmo onde o gate não
bloqueia. Endurecer a faixa cinzenta é decisão do usuário, não do agente.

## Onde o servidor está registrado

| motor | registro |
| --- | --- |
| Claude Code | `~/.claude.json`, `mcpServers.ast-grep` |
| Cursor | `~/.cursor/mcp.json`, `mcpServers.ast-grep` |
| Antigravity | `~/.gemini/settings.json`, `mcpServers.ast-grep` |
| Codex | `~/.codex/config.toml`, `[mcp_servers.ast-grep]` |

Comando fixado por commit, igual nos quatro:

```
uvx --from git+https://github.com/ast-grep/ast-grep-mcp@51d5a23f025c73c02032a98748dc06942548c5e1 ast-grep-server
```

Pré-requisito: a ferramenta `ast-grep` no `PATH` (`brew install ast-grep`), que
o servidor invoca internamente.

As quatro ferramentas estão na allowlist `known_local_read_tools` do gate
global de comunicação; sem isso ele as nega como servidor MCP desconhecido
(`unknown_tool`, fail-closed) e o servidor fica inutilizável. Ver
`docs/SUBSTITUICOES-HUMANAS.md`, item 24.

## Gate negou

Pare e refaça a busca pela ferramenta MCP que a mensagem nomeia. Não contorne,
não troque de binário para escapar do padrão, não desative o hook. Se a busca
era textual literal e foi bloqueada, é falso positivo: registre em
`docs/SUBSTITUICOES-HUMANAS.md` e corrija de forma estreita, com teste nos dois
sentidos.

Regra canônica: repositório `orca-agent-governance`,
`rules/ast-grep-mcp-mandatory.md`.
