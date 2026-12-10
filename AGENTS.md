# Instruções do projeto agent-code-toolkit

Este arquivo é a fonte canônica das instruções persistentes do projeto. Ele
vale para todas as sessões, tarefas e procedimentos executados pelo Codex e
instalados pelo toolkit. As políticas superiores e as autorizações explícitas
do ambiente prevalecem. Na dúvida de escopo, não ampliar permissões nem alcance.

## Fluxo operacional (Codex macOS → GitHub → Codex VPS)

- **Codex (único agente do projeto):** executa análise, planejamento,
  implementação, validação de segurança e testes no macOS, submete mudanças
  para o GitHub e acessa diretamente o Codex remoto na VPS (sem ponte
  intermediária) para sincronizar o ambiente com `main`, aplicar instalações ou
  upgrades e executar prompts no ambiente remoto.
- **Toolkit:** fornece análise determinística de similaridade estrutural
  Python/TypeScript, guardrail MANTIS fail-closed, registro dos servidores MCP
  `ast-grep` e `serena`, segurança Python offline (`mcp-python-security`) e
  gates isolados de release (`deploy-sec-mcp`, `py-deploy-sec-mcp`,
  `ts-deploy-sec-mcp`).

## Trabalho, segurança e testes

- Use o checkout existente e os lockfiles `uv` e `npm` do repositório.
- Se um script novo for necessário, use o interpretador Python do projeto e
  siga TDD vermelho → verde com fixtures e mocks (sem integrações reais),
  cobrindo todos os fluxos de sucesso e pelo menos dois fluxos de exceção por
  sucesso.
- Antes de escrever código Python gerado, execute `scan_python_snippet`. Depois
  de editar Python, execute `scan_python_file`; trate achados com
  `explain_and_remediate_rule` e repita a verificação. Antes de commitar
  mudanças em Python ou dependências, execute `scan_python_project` ou
  `sh scripts/check-python-security.sh` com as ferramentas e o banco
  preparados. Consulte [segurança Python offline](docs/python-security.md).
- Para estrutura de código, use o servidor MCP `ast-grep`; para navegação
  semântica, prefira `serena`. Busca textual literal continua liberada apenas
  para texto, documentos e logs.
- Atualize requisitos, testes, documentação e `manifest/inventory.json`
  (`python3 scripts/build-inventory.py`) juntos. Preserve trabalho humano e
  branches não relacionados.

## Publicação e atualização direta da VPS

1. Faça as alterações em uma branch isolada no macOS. Execute as análises de
   segurança, a bateria de testes (`sh tests/run.sh`), o lint de shell
   (`sh .github/scripts/lint-shell.sh`) e a verificação do inventário
   (`sh install/verify.sh`) antes do commit.
2. Faça commit seletivo (nunca `git add -A` / `git add .`), push pela rota
   autorizada, abra um PR para `main`, acompanhe os checks da CI, conclua com
   squash merge e registre o SHA publicado em `main`.
3. Do macOS, conecte-se diretamente à VPS via SSH e confirme o remoto `origin`,
   a branch `main` e a árvore limpa no clone remoto. Execute `git fetch --prune`
   e `git pull --ff-only` confirmando que o `HEAD` corresponde ao SHA publicado.
4. Execute a simulação do instalador oficial (`--deployment codex-vps --dry-run`)
   para obter o SHA-256 do plano de dependências. Aplique o upgrade aprovado
   conforme as regras abaixo e valide com `toolkit-doctor` (hooks restritos,
   políticas e prontidão dos MCPs `ast-grep` e `serena`).
5. Execute os prompts e verificações diretamente no Codex remoto na VPS,
   confirmando os resultados e registrando o resumo sanitizado na conversa.

## Intervenção humana e logs na VPS

Execute diretamente as etapas autorizadas via SSH e Codex remoto. Peça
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
