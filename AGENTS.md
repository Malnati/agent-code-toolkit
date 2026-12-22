# Instruções do projeto agent-code-toolkit

Este arquivo é a fonte canônica das instruções persistentes do projeto. Ele
vale para todas as sessões, tarefas e procedimentos executados pelo Codex e
instalados pelo toolkit. As políticas superiores e as autorizações explícitas
do ambiente prevalecem. Na dúvida de escopo, não ampliar permissões nem alcance.

## Política operacional de desenvolvimento

- Desenvolva no Codex Cloud (Codex Web) e na VPS Ubuntu, em checkouts
  autorizados ou pelo conector GitHub da sessão. Se o ambiente local
  impedir a edição ou a execução de testes, use o conector para criar e
  atualizar arquivos em uma branch de desenvolvimento. Confira o repositório,
  a base e o SHA atual antes de escrever. Preserve o trabalho de terceiros.
- Use TDD (vermelho → verde), testes unitários, fixtures e mocks. Cubra cada
  fluxo de sucesso com pelo menos dois fluxos de exceção.
- Execute as verificações disponíveis em paralelo à publicação. Registre
  cada uma no PR com comando ou nome, revisão, resultado (aprovada, reprovada,
  indisponível ou pendente) e motivo ou evidência sanitizada. Atualize o
  registro a cada revisão.
- Para qualquer mudança versionável, faça commit, push e pull request sem aprovação prévia.
  Selecione os arquivos, publique a branch de desenvolvimento e abra ou
  atualize o PR para a branch padrão. Com validações pendentes, indisponíveis
  ou reprovadas, publique em Draft Pull Request e registre as pendências.
  A aprovação integral é exigida somente para o merge.
- Proteja credenciais, integridade e escopo em todas as rotas. Revise o diff,
  mantenha as proteções existentes e nunca desabilite hooks nem use o conector
  para contornar uma recusa de segurança.
- O agente responsável decide sobre o merge. Só integre após aprovação de
  todas as validações aplicáveis ao SHA candidato, inclusive CI. Falha,
  indisponibilidade ou pendência bloqueia o merge. Se a revisão mudar,
  revalide antes de integrar.
- Após cada merge, sincronize a branch padrão e confirme a integração pelo PR
  e pelo SHA publicado. Confira as pontas local e remota contra o SHA revisado,
  as worktrees e a ausência de trabalho novo. Exclua as branches integradas
  locais e remotas somente após essas confirmações. Se houver divergência,
  preserve o trabalho e registre a pendência.

## Escopo do projeto

- **Codex** executa análise, planejamento, implementação, segurança, testes e
  publicação no GitHub. Para instalar a política acima no Codex da VPS, use
  `codex-vps-development`. Mantenha a seção idêntica ao artefato distribuído
  em `install/assets/codex/development.md`.
- **Toolkit:** fornece análise determinística de similaridade estrutural
  Python/TypeScript, guardrail MANTIS fail-closed, registro dos servidores MCP
  `ast-grep` e `serena`, segurança Python offline (`mcp-python-security`) e
  gates isolados de release (`deploy-sec-mcp`, `py-deploy-sec-mcp`,
  `ts-deploy-sec-mcp`).

## Trabalho, segurança e testes

- Use o checkout autorizado disponível e os lockfiles `uv` e `npm` do repositório.
  Use o interpretador Python do projeto e isole integrações nos testes unitários.
- Antes de escrever código Python gerado, execute `scan_python_snippet`. Depois
  de editar Python, execute `scan_python_file`. Trate achados com
  `explain_and_remediate_rule` e repita a verificação. Para mudanças em
  Python ou dependências, inclua `scan_python_project` ou
  `sh scripts/check-python-security.sh` com as ferramentas e o banco
  preparados. Consulte [segurança Python offline](docs/python-security.md).
- Para estrutura de código, use o servidor MCP `ast-grep`; para navegação
  semântica, prefira `serena`. Busca textual literal continua liberada apenas
  para texto, documentos e logs.
- Atualize requisitos, testes, documentação e `manifest/inventory.json`
  (`python3 scripts/build-inventory.py`) juntos. Preserve trabalho humano e
  branches não relacionados.

## Publicação e atualização da VPS

1. Inclua as análises de segurança, `sh tests/run.sh`,
   `sh .github/scripts/lint-shell.sh` e `sh install/verify.sh` no registro de
   verificações. Documente limitações no Draft PR. Nunca use `git add -A`
   ou `git add .`.
2. Acompanhe a CI do PR para `main`. Se decidir integrar após a aprovação
   integral, use squash merge e registre o SHA publicado em `main`.
3. Para uma atualização autorizada da VPS, confirme o remoto `origin`,
   a branch `main` e a árvore limpa no clone remoto. Execute `git fetch --prune`
   e `git pull --ff-only` confirmando que o `HEAD` corresponde ao SHA publicado.
4. Simule o instalador oficial (`--deployment codex-vps-development --dry-run`)
   para obter o SHA-256 do plano de dependências. Aplique o upgrade aprovado
   conforme as regras abaixo e valide com `toolkit-doctor` (hooks restritos,
   políticas e prontidão dos MCPs `ast-grep` e `serena`).
5. Execute os prompts e verificações diretamente no Codex remoto na VPS,
   confirmando os resultados e registrando o resumo sanitizado na conversa.

## Intervenção humana e logs na VPS

Execute as etapas autorizadas no ambiente da VPS. SSH é opcional. Peça
intervenção do operador apenas quando a etapa exigir privilégios de `root` ou
autorização humana explícita.

Em `.tmp/vps.md`, mantenha somente o motivo breve da intervenção (com o destino
do log na mesma frase quando aplicável) e a única linha de comando vigente. Não
versione `.tmp/`, logs, backups, estado ou segredos.

1. Quando uma etapa exigir `root` ou autorização humana, entregue uma única
   linha de terminal pronta para copiar e colar. Explique o motivo, o efeito e
   o caminho do log.
2. Execute a linha em um subshell, usando caminhos absolutos entre aspas e
   condicionando etapas dependentes ao sucesso das anteriores. Se `cd` falhar,
   interrompa a operação. Crie um log privado e exclusivo com `umask 077` e
   `mktemp` em `/tmp`, redirecionando `stdout` e `stderr` sem expor segredos.
   Preserve o código de saída e exiba no terminal apenas o código e o caminho
   do log.
3. Em relatórios, scripts e mensagens, informe o nível (`ERRO`, `AVISO`,
   `INFORMAÇÃO` ou `DEPURAÇÃO`), um resumo conciso sem traceback e
   `Próximo passo:`.
4. Ao solicitar ação do operador, encerre a mensagem com **Próximo passo:**,
   peça confirmação ao término e confira o log antes de prosseguir.

Modelo para `sh` na VPS (substitua os caminhos pelos valores absolutos reais):

```sh
( if umask 077 2>/dev/null && log=$(mktemp "/tmp/agent-code-toolkit-vps.XXXXXXXX" 2>/dev/null); then rc=0; ( cd "/caminho/absoluto/do/projeto" || { rc=$?; printf '%s\n' 'ERRO: Falha ao acessar o diretório do projeto. Confira o caminho e as permissões de acesso.' >&2; exit "$rc"; }; "/caminho/absoluto/do/projeto/.venv/bin/python" "/caminho/absoluto/do/projeto/scripts/intervencao.py" ) 2>/dev/null >"$log" 2>&1 || rc=$?; printf 'Código de saída: %s\nLog: %s\n' "$rc" "$log"; else rc=$?; printf 'Código de saída: %s\n' "$rc"; fi; exit "$rc" )
```

## Autenticação na VPS do Framey

Para orca, use o [mapeamento local de credenciais](docs/plano-git-hooks-codex-vps-development.md#credenciais-locais-de-orca).
Em `/opt/agent-code-toolkit`, a chave `AGENT_CODE_TOOLKIT_PAT` de
`/opt/agent-code-toolkit/.env` pertence a Malnati/agent-code-toolkit.
Em `/opt/Framey/workspaces`, a chave `ANEETY_FRAMEY_PAT` de
`/opt/Framey/.env` pertence apenas aos sete repositórios Aneety indicados.
Confira a identidade dos remotos e limite GH_TOKEN à autenticação autorizada.
Não exponha valores ao agente, hooks, builds, contêineres ou relatórios.
Não altere a autenticação global nem versione arquivos privados.
