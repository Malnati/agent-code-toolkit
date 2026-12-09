# Instruções do projeto agent-code-toolkit

Este arquivo é a fonte canônica das instruções persistentes do projeto. Ele
vale para todas as sessões, tarefas, agentes, workers e procedimentos instalados
pelo toolkit. As políticas superiores e as autorizações explícitas do ambiente
prevalecem. Na dúvida de escopo, não ampliar permissões nem alcance.

## Responsabilidades

- **Orca:** entrada única dos fluxos gerenciados. Recebe, registra, normaliza
  metadados e encaminha prompts, anexos, handoffs e retornos, sem interpretar
  intenção, selecionar ferramentas ou executar operações de domínio.
- **Codex:** único motor do projeto. Interpreta intenção, escopo e risco,
  define o plano, decide se esclarece, executa ou delega e consolida evidências.
  Usa o toolkit para selecionar capacidades. O líder divide e integra o
  trabalho; toda entrada e transição de handoff passa pelo Orca.
- **Toolkit:** intercepta e classifica, seleciona uma rota auditável, preserva
  o contrato do pedido e registra o resultado. Não substitui o Codex ou a
  ferramenta de domínio. Sem rota especializada, usa fallback autorizado e
  registra o motivo. Fallback nunca amplia efeitos nem atravessa proteções.
  Escritas no ambiente VPS só são mediadas por recursos tipados do toolkit.

## Trabalho e persistência

- Use as [specs de contratos](docs/specs/01-contratos-e-politica.md) e
  [instalação](docs/specs/02-instalacao-e-aceite.md) e a
  [matriz de aceite](docs/specs/matriz-de-aceite.md). Antes de despachar ou
  integrar, confira as portas e os modelos do [runbook](docs/toolkit-runbook.md).
  Atualize requisitos, testes e referências juntos. Mantenha instruções
  derivadas, presets e memória como referências à revisão canônica, não
  cópias independentes.
- O Codex líder controla o DAG, os contratos compartilhados e a integração.
  Só delegue pelo Orca após o pré-voo obrigatório. Cada worker de escrita
  precisa de worktree e escopo próprios. Preserve trabalho humano e branches
  não relacionados. A matriz não é evidência de execução.
- Reutilize scripts, instalador e lockfiles uv/npm existentes. Se um script
  novo for necessário, use Python do projeto. Siga TDD vermelho → verde com
  fixtures/mocks, todos os sucessos e ao menos dois fluxos de exceção por
  sucesso. Smoke e códigos de saída não substituem evidência de efeito.
- Antes de escrever Python gerado, use `scan_python_snippet`. Depois de
  editar, use `scan_python_file`; trate achados com
  `explain_and_remediate_rule` e repita a verificação. Antes de commitar
  Python ou dependências, use `scan_python_project` ou
  `sh scripts/check-python-security.sh` com ferramentas e banco preparados.
  Veja [segurança Python offline](docs/python-security.md).
- Para estrutura de código, use o MCP ast-grep; busca textual só para
  conteúdo literal. Se uma capacidade exigida faltar, diagnostique a sessão
  sem substituir o controle obrigatório por shell.

## Publicação e acesso ao ambiente

- Valide e publique a fonte primeiro: branch isolada, commit seletivo, PR
  técnico para `main`, checks, squash merge, SHA confirmado e fechamento
  conforme a governança. A publicação da fonte não é uma implantação.
- Na VPS, use a rota técnica obrigatória pelo orquestrador com tmux e o
  instalador oficial. A identidade `orca` é a identidade de leitura do
  alvo; não use SSH direto para executar trabalho técnico ou escrever.
  Use o app Orca pareado para enviar prompts de teste. Somente operações
  autorizadas e mediadas pelo toolkit podem escrever no alvo.
- Aplique upgrades a partir da versão publicada e do plano verificado do
  instalador. Não corrija o alvo manualmente nem use Framey ou IMPA como
  laboratório. Valide primeiro em workspace descartável no alvo.
- Não suponha root ou autorização. Resolva sozinho o que a política já
  permite. Se exigir intervenção, prepare um procedimento testado e uma
  linha de terminal com subshell, diretório e caminhos absolutos, etapas
  condicionadas e log temporário privado. Explique causa, efeito e retomada;
  peça o retorno em **Próximo passo:**, confira o log e só então continue.
  Nunca use o operador para contornar controles.

## Evidências e mensagens

- Informe nível, ocorrência, causa observável e `Próximo passo:` em
  mensagens de operação. Se houver alternativa autorizada que resolva o
  pedido, use-a. Se faltar uma decisão, diga exatamente o que esclarecer.
  Não exponha traceback, credenciais, prompt bruto ou dados protegidos.
- Um bloqueio evitável exige regressão e revisão dos emissores da família
  afetada (leitura ou escrita): hooks, scripts, instruções, skills,
  automações, agentes e integrações aplicáveis. Corrija na fonte, não no alvo.
- O resultado de cada prompt gerenciado gera recibo privado. O último
  resumo sanitizado fica em
  `/Users/mal/GitHub/malnati/agent-code-toolkit/.tmp/vps.md` no controlador.
  A linha de intervenção, quando necessária, integra o resultado de não
  atendimento. Não versione esse arquivo, logs, backups, estado ou segredos.
- Declare atendimento apenas após provar o efeito pedido. Recibo de
  encaminhamento, resposta de diagnóstico, CI verde e execução em laboratório
  não provam por si sós o fluxo real pelo Orca pareado.
