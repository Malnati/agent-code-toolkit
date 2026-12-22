## Política operacional de desenvolvimento

- Desenvolva diretamente no Codex Web, em checkouts autorizados ou pelo
  conector GitHub da sessão. macOS e SSH são opcionais. Se o ambiente local
  impedir a edição ou a execução de testes, use o conector para criar e
  atualizar arquivos em uma branch de desenvolvimento. Confira o repositório,
  a base e o SHA atual antes de escrever. Preserve o trabalho de terceiros.
- Use TDD (vermelho → verde), testes unitários, fixtures e mocks. Cubra cada
  fluxo de sucesso com pelo menos dois fluxos de exceção.
- Antes de publicar, execute todas as verificações disponíveis. Registre cada
  uma no PR com comando ou nome, revisão, resultado (aprovada, reprovada,
  indisponível ou pendente) e motivo ou evidência sanitizada. Atualize o
  registro a cada revisão.
- Para toda solicitação com alterações versionáveis, faça commit seletivo,
  push da branch de desenvolvimento e pull request para a branch padrão.
  Publique entregas parciais em Draft Pull Request mesmo quando faltarem
  ferramentas ou validações. A aprovação integral é exigida para o merge.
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
