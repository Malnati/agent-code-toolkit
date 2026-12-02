## Busca estrutural de código pelo servidor MCP ast-grep (regra permanente)

Vale para todo agente desta máquina, em qualquer projeto e por qualquer motor.
Sem exceção para o motor que lê esta regra.

**Procurar ou conferir estrutura de código passa pelo servidor MCP `ast-grep`**,
nunca por busca textual nem por outra ferramenta de busca estrutural:
`mcp__ast-grep__find_code` (padrão simples), `mcp__ast-grep__find_code_by_rule`
(regra YAML), `mcp__ast-grep__dump_syntax_tree` (descobrir o `kind` e depurar
padrão) e `mcp__ast-grep__test_match_code_rule` (provar que a regra casa o que
se quer). É busca estrutural achar uma definição, uma chamada, uma assinatura,
um decorador, uma classe que herda de outra, um `import`, qualquer forma
sintática, e toda reescrita guiada por essa forma. A busca textual devolve
linha; o AST devolve o nó, sem casar comentário, string nem nome parecido.

**O gate `ast_grep_mcp_mandatory_gate.py` nega duas faixas, ambas sem
ambiguidade:** ferramenta de linha de comando que faz o mesmo trabalho
(`ast-grep`, `sg`, `semgrep`, `comby`, `grit`, `gritql`, `ruleguard`,
`tree-sitter query` — `--version` e `--help` seguem liberados); e padrão do
ast-grep dentro de busca textual, identificado pela metassintaxe `$$$`, que não
tem uso legítimo em shell porque `$$` já é o PID. O gate lê o comando pelo
parser compartilhado, então embrulho não esconde nada: `rtk ast-grep`,
`sudo ast-grep` e caminho absoluto são tratados como `ast-grep`.

**Busca textual literal continua liberada** — `grep -rn TODO`, uma constante,
uma chave de configuração, uma linha de log, um nome de arquivo. Negar isso
inviabilizaria a máquina e os próprios gates. Metavariável de um único `$NOME`
também não bloqueia, porque é indistinguível de variável de shell. Instalar e
subir o servidor seguem liberados (`brew install ast-grep`,
`uvx --from git+... ast-grep-server`): o gate decide pelo executável da
invocação, não por substring. **Lembrete não é permissão:** escolher busca
textual para trabalho estrutural segue sendo descumprimento desta regra mesmo
onde o gate não bloqueia; endurecer a faixa cinzenta é decisão do usuário.

**Servidor registrado nos quatro motores**, com o mesmo comando fixado por
commit: `~/.claude.json` e `~/.cursor/mcp.json` e `~/.gemini/settings.json` em
`mcpServers.ast-grep`, e `~/.codex/config.toml` em `[mcp_servers.ast-grep]`.
Pré-requisito é a ferramenta `ast-grep` no `PATH`. As quatro ferramentas estão
em `known_local_read_tools` do gate global de comunicação; sem isso ele as nega
como servidor desconhecido e o servidor fica inutilizável.

Gate negou: pare e refaça a busca pela ferramenta MCP que a mensagem nomeia.
Não contorne, não troque de binário para escapar do padrão, não desative o
hook. Busca textual literal bloqueada é falso positivo: registre e corrija de
forma estreita, com teste nos dois sentidos.

Regra canônica: repositório `orca-agent-governance`,
`rules/ast-grep-mcp-mandatory.md`.
