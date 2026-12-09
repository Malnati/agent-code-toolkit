# Spec 02 — Instalação, orquestração e aceite

**Estado:** baseline de implementação, sem ativação nesta onda.
[Instruções](../../AGENTS.md) · [Contratos](01-contratos-e-politica.md) ·
[Matriz](matriz-de-aceite.md).

## Distribuição e operação

- **OP-01 — Plataformas e dependências.** Evolua o
  [instalador oficial](../install.md). Detecte SO, arquitetura, perfil e
  versão com registro por etapa. Resolva dependências pelos pins e
  lockfiles do projeto; verifique integridade antes de instalar. Se faltar
  pré-requisito, descreva a ação autorizada sem escrever fora do prefixo.
  Cubra instalação nova e reinstalação idempotente em macOS e Ubuntu,
  incluindo o perfil Codex/Orca disponível para o destino.
- **OP-02 — Upgrade e rollback.** O plano declarado da instalação enumera
  escopo, arquivos, dependências e serviços; conserve a correspondência
  com o SHA publicado e o hash de aprovação do instalador quando exigido.
  Preserve entradas manuais e políticas vigentes. Capture estado anterior,
  aplique somente arquivos gerenciados, verifique hashes e saúde, e use
  rollback limitado aos itens da execução se a aplicação falhar. Registre
  tanto falha inicial quanto eventual falha de rollback.
- **OP-03 — Ambiente de prova.** Use workspace descartável dentro da área
  autorizada da VPS pareada, prefixo e checkout isolados, dados sintéticos,
  remoto Git descartável e serviços de fixture. Nenhuma escrita em
  Framey, IMPA ou outro workspace ativo. Faça trabalho técnico remoto pelo
  orquestrador obrigatório com tmux; o Orca App pareado é entrada dos
  prompts de prova. A identidade de leitura do alvo é `orca` na rota
  autorizada; não use SSH direto como executor nem para escrita. Na VPS,
  todas as escritas do produto passam pelo toolkit, inclusive as de teste.
- **OP-04 — Privilégio.** Não elevar por padrão. Se root ou autorização
  humana forem necessários, pare só a etapa afetada, mantendo o progresso
  seguro. Reuse ferramenta existente ou teste o script Python do projeto
  em fixtures (sucesso e dois erros por fluxo). Entregue uma linha em
  subshell com diretório e caminhos absolutos, operações dependentes
  condicionadas, `umask 077`, log privativo via `mktemp` e código de saída
  preservado. Diga causa, efeito e ponto de retomada. Verifique o log
  devolvido antes de continuar; intervenção não contorna proteção.
- **OP-05 — Relatório.** O controlador registra recibos sanitizados por
  pedido e atualiza atomicamente o último resultado em
  `/Users/mal/GitHub/malnati/agent-code-toolkit/.tmp/vps.md`, de modo
  privado e ignorado pelo Git. A falha de geração não destrói o último
  relatório válido nem comprova atendimento do pedido atual. Use
  estritamente um destes formatos:

  Sucesso:
  ```markdown
  # Objetivo atendido
  - Pedido: <resumo fiel e sanitizado>
  - Evidências: <efeito observado e como verificá-lo pelo Orca>
  - Próximos passos (inferência):
    - <ação sugerida ou nenhuma ação necessária>
  ```

  Não atendimento:
  ```markdown
  # Objetivo NÃO atendido
  - Pedido: <resumo fiel e sanitizado>
  - Impedimentos: <causas observadas e como verificá-las pelo Orca>
  - Próximos passos (inferência):
    - <ação segura ou linha de intervenção autorizada, quando necessária>
  ```

## DAG e divisão

| Onda | Depende de | Dono e entrega |
| --- | --- | --- |
| 0 — Baseline | — | Codex líder: instruções, estas specs e matriz; sem implementação ou ativação. |
| 1 — Fatia vertical | 0 | Líder separa entrada/correlação Orca de roteador/catálogo/fixtures. Integra busca estrutural, fallback, negativa por política e relatório. |
| 2 — Cobertura | 1 | Um worker amplia descoberta e transformação; outro cobre filesystem, Git e ciclo de desenvolvimento. Dividir em tarefas com arquivos de escrita exclusivos. |
| 3 — Distribuição e prova | 2 | Líder integra instalador e publica. Revisor Codex somente leitura confere recibos e tenta refutar o GO. Operador intervém só quando autorizado e necessário. |

O líder entrega briefs e recebe retornos pelo Orca. Execute pré-voo antes de
lançar workers. Use até dois workers de escrita por onda, cada qual em
worktree própria; um integrador altera contratos compartilhados e inventário.
Não trocar de motor para contornar bloqueio. Sessões, logs e resultados
privados não fazem parte do commit. Skills `toolkit-delivery` e
`toolkit-release-proof` são trabalho posterior; devem referenciar o baseline,
não duplicá-lo.

**Brief mínimo:** requisito/matriz, SHA base, escopo de arquivos, exclusões,
dependências, efeito autorizado, testes e evidência requerida.

**Retorno mínimo:** estado, commit, paths alterados, testes e resultados,
refs de evidência sanitizados, impedimentos e próximo passo.

## Gate de conclusão

1. Especificação e matriz versionadas, com IDs estáveis. Valide referências e
   divergência entre instruções e ativos derivados. Antes de publicar o
   produto, confirme scans exigidos e CI macOS/Ubuntu.
2. Valide protocolos e efeitos com fixtures; use TDD vermelho → verde e
   ao menos dois fluxos de exceção por sucesso. Aceite de publicação inclui
   SHA registrado, squash merge, sincronização e fechamento verificáveis.
3. Instale o SHA publicado no workspace autorizado. Prove instalação,
   atualização, reinstalação e rollback sem tocar projetos ativos. Registre
   versões, escopo e diferenças antes/depois.
4. Pelo Orca pareado, execute a matriz com prompts e recibos correlacionados
   para as cinco categorias. Use os dois formatos de saída e prove
   tentativa perdida, ausência de rota e bloqueio legítimo. Nenhuma
   alternativa a esse percurso (CI, doctor, chamada MCP avulsa) conta como
   aceite integral. Classifique falta de evidência como não validado.
