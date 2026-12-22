# Integração com o Codex

O toolkit integra o guard MANTIS, o bloco de regras e (no perfil `full`) os
servidores MCP `ast-grep` e `serena` exclusivamente no **Codex**. MCPs
opcionais são configurados diretamente pelo usuário fora dos blocos gerenciados.

| Componente | Destino padrão (respeita `CODEX_HOME`) |
| --- | --- |
| Hooks MANTIS | `~/.codex/hooks.json` (grupos aninhados `PreToolUse`, `PostToolUse` e, no perfil restrito, `Stop`) |
| Arquivo de regras | `~/.codex/AGENTS.md` |
| Servidores MCP (usuário) | `~/.codex/config.toml` (`[mcp_servers.*]`) |
| Servidores MCP (checkout) | `.codex/config.toml` (`[mcp_servers.*]`) |

## Comando registrado

O guard é sempre invocado pelo caminho absoluto do prefixo com `--format codex`:

```sh
<prefix>/bin/mantis-guard --phase pre --format codex
<prefix>/bin/mantis-guard --phase post --format codex
```

Nos deployments `codex-vps` e `codex-vps-development`, os eventos `PreToolUse`,
`PostToolUse` e `Stop` recebem `--restricted-shell <prefix>/bin/toolkit-doctor`.
O guard também aceita `--format stderr` para execução direta via linha de
comando, retornando `0` para permitido e `2` para bloqueio fail-closed, sempre
terminando com `Próximo passo:`.

## Idempotência

- Entradas gerenciadas contêm o caminho do prefixo e são reconciliadas sem
  duplicar hooks; reexecutar `install` preserva hooks externos e registros de
  confiança.
- Blocos Markdown usam `<!-- BEGIN agent-code-toolkit -->` /
  `<!-- END agent-code-toolkit -->`; existe no máximo um bloco por arquivo.
- O TOML do Codex usa `# agent-code-toolkit MCP <nome> begin/end` (ou
  `# BEGIN agent-code-toolkit` / `# END agent-code-toolkit`) e recusa duplicar
  uma tabela `[mcp_servers.*]` manual existente fora do bloco.
- Cada arquivo alterado recebe backup `*.bak.<timestamp>` antes da escrita.

## Remoção

`install/install.sh uninstall --yes` remove apenas as entradas gerenciadas do
Codex. Backups e configurações externas permanecem no disco para auditoria.

## MCPs opcionais

Configure servidores adicionais em `~/.codex/config.toml` ou `.codex/config.toml`
fora dos blocos gerenciados pelo toolkit. Nenhum clone ou binário externo é
descoberto automaticamente.

## Registro MCP por checkout ou usuário

| Escopo | Arquivo |
| --- | --- |
| Checkout (`--scope repo`, padrão) | `.codex/config.toml` (excluído via `.git/info/exclude`) |
| Usuário (`--scope user`) | `~/.codex/config.toml` ou `$CODEX_HOME/config.toml` |

O registro MCP não executa o Codex e não modifica hooks. Aprovações por
ferramenta (`[mcp_servers."<nome>".tools.*]`) são preservadas em reaplicações
quando o transporte não muda.

## Preferência por MCP antes de executar ferramentas

O hook MANTIS interpreta a **chamada proposta** pelo Codex, não o texto livre
do prompt. Reconhece invocações diretas de analisadores estruturais, prefixos
comuns de shell e a metassintaxe `$$$` em busca textual. Busca literal, builds,
testes e consultas `--help` / `--version` não são redirecionados. Não é um
interpretador nem uma sandbox: não inspeciona scripts chamados por nome nem
reconstrói todas as expansões possíveis do shell.

Em vez de executar um cliente MCP por fora do controle de permissões, o guard
bloqueia o shell e orienta uma nova chamada nativa ao MCP `ast-grep`. Se o MCP
não carregar, execute `install/install.sh mcp doctor --scope user --agents codex --servers ast-grep`
com o `--prefix` usado na instalação; não substitua a busca estrutural por shell.

## Perfil restrito Codex na VPS

O deployment `codex-vps-development` inclui a
[política operacional](../AGENTS.md#política-operacional-de-desenvolvimento)
no bloco gerenciado de `AGENTS.md` do usuário. O arquivo distribuído
[`development.md`](../install/assets/codex/development.md) deve coincidir com
a seção canônica. Uma atualização portátil preserva a seleção. Escolher
`codex-vps` explicitamente remove a seção de desenvolvimento do bloco
gerenciado e mantém os hooks restritos.

O conector GitHub depende das permissões da sessão. Quando o ambiente local
impedir edição ou testes, confira o SHA e o escopo da branch de desenvolvimento
no conector antes de criar ou atualizar arquivos. Registre cada verificação no
PR e mantenha a entrega em Draft enquanto houver pendências. Reconfirme o SHA
após a CI e antes do merge. Nenhum perfil amplia permissões de shell, fornece
credenciais ou autoriza ignorar uma negativa de segurança.

O deployment [Codex em servidor Ubuntu (VPS)](install.md#codex-em-servidor-ubuntu-vps)
registra `ast-grep` e `serena` na configuração global do Codex e fornece a
política de nomenclatura para arquivos gerenciados em `~/.codex` (deixando
credenciais, sessões, logs, caches e bancos fora das regras).

Para edições interceptadas, inclusive `apply_patch`, cada arquivo segue a
política do destino mesmo quando o Codex é aberto em outro checkout. No perfil
restrito, `PreToolUse` recusa edições fora da worktree e em destinos protegidos;
validações de nome, formato e estilo ocorrem em `PostToolUse` e `Stop`.

No `PreToolUse` do perfil restrito, a negativa distingue busca por padrão
sintático (`ast-grep`), navegação por símbolo ou referência (`serena`) e análise
de segurança. A sugestão considera a linguagem, o artefato e a operação, sem
repetir argumentos, caminhos nem erros da chamada recusada. O exemplo fictício
de `find_code` só aparece se o registro local e a distribuição corresponderem à
versão verificada em `ast-grep-router-evidence.json`.

`PostToolUse` verifica os arquivos das edições observadas; `Stop` também
verifica alterações no índice e na worktree, incluindo renomes, exclusões e
arquivos novos não ignorados. Ambos reusam `code-check` em um espelho temporário
sem executar configuração JavaScript, scripts ou plugins do checkout. Falha de
infraestrutura, limite de tempo ou configuração obrigatória não suportada
resulta em validação incompleta, nunca em aprovação. `Stop` solicita no máximo
uma rodada de correção por turno e nenhum hook desfaz edições.

### Consultas semânticas em checkouts mistos

Com Serena v2, selecione `agent_interface: tools` na configuração de usuário
para disponibilizar as operações de símbolos diretamente ao Codex. Confira
`get_symbols_overview` com um arquivo real. O runtime MCP é offline. Prepare
o servidor de linguagem antes de abrir a sessão. Em checkouts Python e
JavaScript, declare `python_basedpyright` e `typescript` no campo
`language_servers` do projeto local Serena. Associe o BasedPyright ao binário
do prefixo. O servidor TypeScript usa as versões fixadas pelo runtime Serena.
