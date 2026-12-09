# Integracao por motor

## Escopo e terminologia de integração (atenção)

[Pareamento W1](install.md#w1-proveniencia-e-pareamento) é a ligação entre
cliente Orca local e host Orca instalado. Salvo menção explícita, as
integrações abaixo tratam do toolkit e de seus motores: pacote, imagem ou
commit do toolkit não identificam o artefato pareado. Use o
[registro de proveniência do host](w1-orca-intake.md) para essa identificação.

Todos os motores recebem o guard MANTIS e o bloco de regras. O perfil `full`
adiciona MCP `ast-grep` e `serena`. MCPs opcionais sao configurados pelo usuario.

| Motor | Hooks MANTIS | Arquivo de regras | MCP |
| --- | --- | --- | --- |
| Claude Code | `~/.claude/settings.json` (`PreToolUse`/`PostToolUse`) | `~/.claude/CLAUDE.md` | `~/.claude.json` (`mcpServers`) |
| Codex CLI | `~/.codex/hooks.json` (grupos aninhados) | `~/.codex/AGENTS.md` | `~/.codex/config.toml` (`[mcp_servers.*]`) |
| OpenCode | plugin `~/.config/opencode/plugins/` via `opencode.json` | `~/.config/opencode/AGENTS.md` | `opencode.json` (`mcp` ou `mcp.servers`) |
| Cursor | `~/.cursor/hooks.json` (`preToolUse`/`postToolUse`) | `~/.cursor/rules/agent-code-toolkit.mdc` | `~/.cursor/mcp.json` |
| Copilot CLI | `~/.copilot/hooks/mantis-guard.json` | `~/.copilot/copilot-instructions.md` | `~/.copilot/mcp-config.json` |
| Gemini CLI legado | `~/.gemini/config/plugins/mantis-guard/` | `~/.gemini/GEMINI.md` | `~/.gemini/settings.json` |
| Antigravity | `~/.gemini/config/hooks.json` (grupo independente) | `~/.gemini/GEMINI.md` | `~/.gemini/config/mcp_config.json` |

## Comandos registrados

O guard e sempre invocado pelo caminho absoluto do prefixo, com `python3 -B` e
o formato de saida do motor:

| Motor | Comando |
| --- | --- |
| Claude | `python3 -B <prefix>/bin/mantis-guard --phase pre` |
| Codex | `... --phase pre --format codex` |
| Cursor | `... --phase pre --format cursor` |
| Copilot | `... --phase pre --format copilot` |
| Antigravity | `... --phase pre --format antigravity` |
| Gemini | `... --phase pre` |
| OpenCode | plugin JS executa `... --phase pre` e lanca erro se o guard retornar 2 |

Formatos de saida: `stderr` (Claude, Gemini), `codex`, `cursor` (JSON com
`permission: deny`), `copilot`. O guard retorna `0` para permitido e `2` para
bloqueio fail-closed, sempre terminando com `Proximo passo:`.

## Idempotencia

- Entradas gerenciadas contem o caminho do prefixo e sao removidas antes de
  serem recriadas; executar `install` duas vezes nao duplica hooks.
- Blocos Markdown usam `<!-- BEGIN agent-code-toolkit -->` /
  `<!-- END agent-code-toolkit -->`; existe no maximo um bloco por arquivo.
- Codex TOML usa `# BEGIN agent-code-toolkit` / `# END agent-code-toolkit` e
  recusa duplicar tabela `[mcp_servers.*]` que ja exista fora do bloco.
- Cada arquivo alterado ganha backup `*.bak.<timestamp>` antes da escrita.

## OpenCode

O plugin e gerado em
`<prefix>/share/agent-code-toolkit/opencode/mantis-guard-plugin.js` e registrado
em `plugin` como `file://...`. Ele executa o guard antes de ferramentas de
escrita/shell e converte bloqueio em erro visivel para o agente.

## Remocao

`install/install.sh uninstall` remove as entradas gerenciadas de cada motor
selecionado. Backups permanecem no disco para auditoria.

## MCPs opcionais

Configure servidores adicionais no arquivo nativo do seu agente, fora dos blocos
gerenciados pelo toolkit. Nenhum clone ou binario externo e descoberto automaticamente.
A branch `fix/codex-first-install` preserva configuracoes Codex externas ao toolkit.

## Registro MCP por checkout ou usuário

| Agente | Checkout | Usuário |
| --- | --- | --- |
| Claude Code | `.mcp.json` | `~/.claude.json` |
| GitHub Copilot | `.mcp.json` (compartilha o registro local com Claude) | `~/.copilot/mcp-config.json` ou `COPILOT_HOME` |
| Codex | `.codex/config.toml` | `~/.codex/config.toml` ou `CODEX_HOME` |
| Cursor | `.cursor/mcp.json` | `~/.cursor/mcp.json` |
| Antigravity | `.agents/mcp_config.json` | `~/.gemini/config/mcp_config.json` |
| OpenCode | `opencode.jsonc` ou `opencode.json` existente | Mesmos nomes em `$XDG_CONFIG_HOME/opencode` (padrão: `~/.config/opencode`) |

Use `--opencode-version 1` para o esquema legado. O instalador não migra
automaticamente os arquivos do Gemini CLI nem altera decisões de confiança
dos agentes. O registro não executa o agente e não modifica hooks.

## Preferência por MCP antes de executar ferramentas

O hook MANTIS interpreta a **chamada proposta** pelo agente, não o texto livre
do prompt. Reconhece invocações diretas dos analisadores estruturais, alguns
prefixos de shell e a metassintaxe `$$$` em busca textual. Busca literal,
builds, testes e consultas `--help`/ `--version` não são redirecionados.
Não é um interpretador ou uma sandbox: não inspeciona scripts chamados por
nome ou reconstrói todas as expansões possíveis do shell.

Os hooks não trocam o nome da ferramenta solicitada por uma chamada MCP
autorizada no mesmo evento. Em vez de executar um cliente atrás do controle
de permissões do agente, o guard bloqueia o shell e orienta uma nova chamada
nativa a `ast-grep`. Se o MCP não carregar, execute `mcp doctor` antes de
repetir; não use shell como substituto da busca estrutural.

Antigravity usa o grupo independente `agent-code-toolkit-mantis` em
`~/.gemini/config/hooks.json`; o formato de resposta é o nativo do Antigravity.
O instalador não substitui um grupo preexistente com o mesmo nome e conteúdo
divergente. Verifique em `/hooks` após reiniciar o agente.

O deployment [Codex e Orca](install.md#codex-e-orca-em-servidor-ubuntu)
registra ast-grep e Serena na configuração global do Codex. Use ast-grep
para busca estrutural e Serena para navegação semântica. Se ast-grep estiver
indisponível, interrompa a busca estrutural e confira o registro com
`install/install.sh mcp doctor --scope user --agents codex --servers ast-grep`
e o `--prefix` usado na instalação.

O MANTIS executa nos hooks nativos do Codex. O deployment fornece políticas
para os arquivos de configuração gerenciados em `~/.codex` e
`~/.config/orca`. Credenciais, sessões, logs, caches e bancos ficam fora
das regras de nomes. Para edições interceptadas, inclusive `apply_patch`,
cada arquivo segue a política do destino, mesmo quando o Codex está aberto
em outro checkout. No perfil restrito, o PreToolUse recusa edições fora da
worktree e em destinos protegidos. Validações de nome, formato e estilo
ocorrem após a gravação. Os outros perfis e motores mantêm seus hooks anteriores.

Somente no PreToolUse do perfil restrito, a negativa distingue busca por
padrão sintático (ast-grep), navegação por símbolo ou referência (Serena)
e análise de segurança. A sugestão de scanner considera a linguagem, o
artefato e a operação; não trata ferramentas diferentes como equivalentes.
A razão não repete argumentos, caminhos nem erros da chamada recusada.
O exemplo de busca por padrão é fictício e só aparece se o registro local
e a distribuição corresponderem à versão cujo esquema foi verificado.
Isso não prova que o MCP está disponível na
sessão. Confira as ferramentas da própria sessão; a negativa permanece
válida e o hook não inicia servidores.

O PostToolUse verifica os arquivos das edições observadas. O Stop também
verifica alterações no índice e na worktree, incluindo renomes, exclusões e
arquivos novos não ignorados. Ambos reusam `code-check` em um espelho temporário
sem executar configuração JavaScript, scripts ou plugins do checkout.
O modo de hook aceita as regras declarativas `.ls-lint.yml` e o layout
`sgconfig.yml` dos templates, Ruff isolado e opções estáticas de Prettier em
`.prettierrc.json`; a validação completa (incluindo ESLint, plugins e layouts
personalizados) continua na CI isolada. Falha de infraestrutura, limite de
tempo ou configuração obrigatória não suportada resulta em validação
incompleta, nunca em aprovação. O Stop pede no máximo uma rodada de correção
por turno, e nenhum hook desfaz uma edição.
