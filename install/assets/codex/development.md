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
