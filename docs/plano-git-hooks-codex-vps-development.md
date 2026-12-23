# Automação local com Git hooks e desenvolvimento na VPS

Plano e critérios de aceite para Malnati/agent-code-toolkit e os sete clones
do Framey. Revisão de referência `8ea627bf139f76d28d9999a78944c57ed1b703b5`
(PR #33). A política de desenvolvimento já existe nessa revisão. Os três
hooks do Codex continuam restritos. A instalação de um perfil por si só não
comprova edição, execução de testes ou publicação na VPS.

## Ambientes de desenvolvimento e aceite

O trabalho ocorre no Codex Cloud e na VPS Ubuntu. A suíte e a validação de
segurança rodam em Linux. Para testar o instalador, use Ubuntu 24.04
descartável. Registre separadamente a implantação e o diagnóstico da VPS
real. Não agende verificações de macOS nem exija esse resultado para o
merge. Durante a migração, preserve os nomes dos checks Ubuntu e confirme
se a proteção da branch exige algum contexto obsoleto.

## Entregas e dependências

| Prioridade | Entrega | Condição de saída |
| --- | --- | --- |
| P0.1 | Publicação parcial e upgrade da conta de desenvolvimento | Draft PR rastreável, segredos privados, atualização sem APT em máquina provisionada e recusas testadas |
| P0.2 | Executor Python e Git hooks no toolkit | Paridade por etapa e sistema, resultados reprodutíveis e política de merge exercitada |
| P0.3 | Permissões de desenvolvimento por projeto | Edição e testes reais, isolamento, diagnóstico, reinício e reversão comprovados |
| P0.4 | Retirada do GitHub Actions | Proteção da main preservada, templates migrados, nenhuma execução do escopo em instalação, upgrade, PR e merge |
| P1.1 | Adoção no Framey | Diagnóstico, correções MANTIS e migração aprovada por checkout |
| P1.2 | Deploy em /opt/Framey | Validação pública, login, restauração e rollback comprovados |

Trabalhar em paralelo quando não houver dependência entre operações.
Não introduzir monitoramento contínuo, agendadores, polling ou esperas
artificiais. Usar exclusão mútua sem espera, limites de duração e retomada
explícita. Registrar impedimentos separadamente para cada entrega.

## Publicação incremental

Para toda alteração versionável, fazer commit seletivo, push e abertura ou
atualização de PR sem aguardar aprovação. Usar uma branch de desenvolvimento
a partir da main atualizada e revisar o diff. Se a execução local estiver
indisponível, seguir a política do [AGENTS.md](../AGENTS.md) e usar o conector
autorizado. Respeitar recusas de segurança, proteger credenciais e preservar
trabalho humano. Registrar revisão, comando, resultado, evidência sanitizada e
próxima ação por verificação. Publicar parcelas em Draft PR. Uma falha ou
pendência mantém o PR sem merge. O agente decide pela integração somente
após aprovação integral da revisão candidata e das revisões obrigatórias.

Abertura e atualização de Draft PR podem disparar os workflows vigentes.
Consultar os checks exigidos e os responsáveis antes do corte. Enquanto a
substituição estiver em andamento, não iniciar execuções adicionais apenas
para medir paridade. Medir as execuções anteriores, o uso de recursos locais
e os disparos residuais por repositório, sem presumir um valor de cobrança.

## Migração de Actions para Python

| Origem na base | Trabalho e aceite |
| --- | --- |
| `.github/workflows/ci.yml`, job test | Orquestrar ShellCheck, suíte completa com similaridade, Ruff, ls-lint, ast-grep, lint e typecheck TypeScript, testes dos analisadores e CLI, inventário, instalação e simulação em HOME temporário. Validar em Ubuntu com as políticas nativas do Codex. |
| Mesmo arquivo, job codex-vps | Executar em Ubuntu 24.04 descartável com snapshot do SHA candidato. Isolar o provisionamento privilegiado dos hooks e da conta operacional. |
| `.github/workflows/python-security.yml` | Reproduzir pins, lint, pytest, preparação da base e auditoria offline em rede efetivamente isolada. Bloquear aprovação se o isolamento ou a base falharem. |
| `.github/actions/mantis/action.yml` | Preservar .ls-lint.yml, verificação do binário por digest e code-check. |
| `install/ci/workflows/agent-code-toolkit-v0.1.0.yml` e `agent-code-toolkit-v0.1.1.yml` | Reconhecer versões históricas sem distribuir YAML executável. Preservar versão Node, lockfiles e seleção por componente. |
| `packages/mantis-guard/templates/common/.github/workflows/mantis.yml` | Substituir a geração pelo instalador de hooks. Cobrir abertura e atualização de PR e a revisão combinada da fila de merge quando utilizada. |
| `.pre-commit-config.yaml` e `templates/common/.githooks/pre-push` | Reaproveitar segurança Python e code-check. Validar o conteúdo exato enviado, sem duplicar verificações. |

Reutilizar os componentes de `install/ci/run-checks.py`, `install/ci/check.sh`
e `packages/mantis-guard/scripts/ci_profiles.py`. Alterar `project_ci.py` e
`mantis_init_repo.py` nesse pacote, instaladores, templates, testes de
consumidor, inventário, documentação e referências nas rotinas de release.

1. Inventariar eventos, permissões, plataforma, dependências, artefatos,
   variáveis necessárias e status obrigatórios em cada repositório.
2. Simular adesão e classificar arquivos oficiais por versão e conteúdo.
   Tratar também variantes .yaml, -custom.yml, personalizações e versões
   futuras. Uma cópia em .github/workflows ainda pode ser executada.
3. Guardar cópia privada verificável de arquivos e configurações anteriores
   fora do diretório de workflows. Interromper conflitos antes da primeira
   gravação. Preservar workflows de terceiros e solicitar revisão de colisões.
4. Instalar o executor e integrar os hooks por clone. Comprovar paridade
   sobre o mesmo conteúdo em cada plataforma. Validar upgrade, segunda
   aplicação sem diferenças, desinstalação e rollback de falha parcial.
5. Validar a publicação confiável do status do SHA e tornar esse status
   obrigatório sem intervalo de merge desprotegido. Se os workflows forem
   interrompidos antes disso, manter o merge bloqueado até a substituição.
6. Remover as definições e a Action composta substituídas. Atualizar
   SCAN_ROOTS e os testes que esperam YAML. Preservar as regras YAML dos
   analisadores. Demonstrar que nenhum caminho de instalação recria Actions.
7. Confirmar o resultado com inspeção de arquivos, regras, registros de
   execução e testes de consumidor. Reverter a configuração pelos backups
   se necessário. A reativação de automação externa exige decisão explícita.

### Verificação da retirada no toolkit

Use o [laboratório Ubuntu](../lab/README.md#revisão-ubuntu-e-instalação-descartável)
e [teste o pre-push por clone](install.md#pre-push-do-projeto). O pre-push
local verifica os commits enviados e encadeia o executável anterior.
A validação integral e o registro do status no GitHub são etapas separadas.
O aceite de P0.4 ainda depende da proteção obrigatória e da conferência de
execuções na revisão integrada.

## Contrato proposto para toolkit-hooks

Os comandos desta seção são metas de implementação. Usar Python do projeto,
ambientes isolados e ferramentas fixadas. Nenhum hook deve baixar ferramentas
arbitrárias, instalar pacotes de sistema ou enviar segredos ao código candidato.

| Operação | Resultado esperado |
| --- | --- |
| install, upgrade, uninstall | Gerenciar somente os componentes próprios por clone. Considerar core.hooksPath, worktrees, links, caminhos com espaços, permissões e hooks personalizados. |
| doctor | Conferir raiz real, origem, política, configuração efetiva, ferramentas, hashes, MCPs e prontidão offline. |
| run pre-commit | Examinar o índice, inclusive commits parciais. Bloquear credenciais e alterações indevidas. Registrar validações pendentes admissíveis em Draft. |
| run commit-msg | Aplicar regras da mensagem sem imprimir texto privado. |
| run pre-push | Ler todas as referências em stdin. Tratar primeiro push, tags, múltiplas refs, exclusões e mudanças não lineares. Isolar objetos por SHA e distinguir publicação parcial da integração. |
| run post-merge e run post-checkout | Diagnosticar compatibilidade após operação concluída. Nunca executar automaticamente instaladores de uma revisão não confiável. |
| run all, validate-pr, report | Testar a revisão exata em clone isolado. Consolidar evidências e preservar o código de saída. |
| publish-status | Publicar somente resultado autenticado da revisão candidata. |
| merge-pr, cleanup-branches | Integrar com SHA esperado e executar a limpeza confirmada, com simulação e retomada idempotente. |

Restringir concorrência e isolar temporários. Deduplicar por conteúdo,
política, ferramentas, lockfiles, versão da base, plataforma e ambiente.
Descartar cache inválido ou obsoleto. Nunca reaproveitar aprovação de outra
revisão. A instalação dos hooks em cada clone deve ser explícita e verificável.

### Validação independente e limpeza

Um commit via API e um merge pelo site não acionam os hooks da VPS.
Disponibilizar validação sob demanda por executor confiável separado do
publicador. O código candidato não recebe credencial de status ou merge.
O publicador verifica origem das evidências, repositório, SHA da base e do
head, árvore combinada, política, emissor e testes. Recusar relatórios
editáveis sem autenticação. Invalidar o resultado se a base ou o head mudar.
Conferir conflitos, aprovações, SHA e proteção imediatamente antes do
squash merge. Para fila de merge verificar também a revisão combinada.

O Python deve confirmar PR integrado, conteúdo e SHA publicado, atualizar a
main por avanço rápido e comparar as pontas antes de excluir. Recusar branch
padrão, protegida, com outro trabalho, em uso por worktree ou divergente.
Excluir a referência remota apenas se ainda apontar ao SHA revisado e tratar
a exclusão local com a mesma cautela. Reconciliar falhas parciais, branch já
ausente e merge feito fora do executor por comando explícito. Registrar cada
resultado. Não depender de Actions nem da limpeza automática do GitHub.

## Desenvolvimento na VPS

Manter os deployments portátil, codex-vps e codex-vps-development distintos.
Preservar o comportamento do perfil restrito e as escolhas de dependências
minimal e full. Nenhum upgrade silencioso amplia permissões. Manter a seleção
explícita por usuário e oferecer reversão testada.

- Separar o provisionamento do Ubuntu da [atualização da conta](install.md#upgrade-da-conta-sem-apt).
  Conferir dependências, digest, backups e pré-requisitos. Usar o instalador
  oficial. O upgrade sem APT não concede ao Codex permissão de executar shell.
- Estender `install/render_config.py`, `install/codex-doctor.py` e
  `install/codex-workspace.py`. Preservar configurações externas e blocos
  humanos, instruções persistentes, confiança e regras nativas. Diagnosticar
  diferenças entre hooks, instruções, GitHub e permissões do SO.
- Em `packages/mantis-guard/hook/mantis_repo_guard.py`, manter PreToolUse,
  PostToolUse e Stop. Validar raiz real, remoto, destinatário, operação e
  argumentos. Autorizar edição, análise, testes, builds, publicação e deploy
  rootless por capacidade. Negar escape por links, alteração de controles,
  leitura bruta de credenciais, comandos fora da política e elevação.
- Validar as edições com MANTIS. Conferir alterações do índice e da árvore
  ao encerrar. Testar início no diretório pai, dentro do projeto, reinício,
  retomada, upgrade e retorno ao perfil anterior. Comprovar também que o
  perfil básico continua restrito.
- Para intervenção humana indispensável, informar finalidade e conta, usar
  comando único com caminhos absolutos, umask 077 e log exclusivo privado,
  verificar código de saída e evidência sanitizada. Nunca solicitar root para o agente.

### Credenciais locais de orca

| Identidade e checkout | Arquivo privado | Chave |
| --- | --- | --- |
| Malnati/agent-code-toolkit em `/opt/agent-code-toolkit` | `/opt/agent-code-toolkit/.env` | `AGENT_CODE_TOOLKIT_PAT` |
| Sete slugs Aneety da seção Framey em `/opt/Framey/workspaces` | `/opt/Framey/.env` | `ANEETY_FRAMEY_PAT` |

Documentar o mapeamento aplicável nas instruções locais de cada raiz. Nunca
distribuir credenciais ou impor caminhos pessoais aos outros usuários.
Conferir remoto HTTPS de leitura e escrita, reescritas e host. Recusar
ambiguidade, URLs com credenciais, links, arquivo alheio, permissão diferente
de 0600 e chave ausente, vazia ou duplicada. Ler apenas a chave esperada sem
avaliar shell. Não trocar um token pelo outro.

Limitar GH_TOKEN à autenticação autorizada. A referência Git é
`git -c credential.helper= -c 'credential.https://github.com.helper=!/usr/bin/gh auth git-credential' <operação>`.
Isolar o ambiente dos hooks, inclusive pre-push. Não usar gh auth login,
alterar autenticação global ou transmitir tokens a MCPs, testes, builds,
contêineres, argumentos, relatórios ou backups. Verificar índice e artefatos
com sentinelas fictícias. Arquivo privado já rastreado bloqueia publicação.

## Critérios de conclusão

1. Desenhar requisitos, fronteiras de confiança, riscos, dependências e
   recuperação. Antes de criar funções, classes, hooks ou serviços, executar
   `analyze-similarity --target <repo> --output-dir <repo>/.report/similarity`.
   Usar ast-grep e Serena conforme as instruções persistentes.
2. Enumerar todos os fluxos observáveis. Para cada sucesso escrever primeiro
   um teste unitário positivo e dois de exceções distintas. Para N sucessos,
   exigir N positivos e pelo menos 2N negativos, sem compensação entre fluxos.
   Desdobrar cada variante das tabelas em casos próprios. Não limitar a suíte
   aos exemplos. Falha de preparação não conta como teste vermelho.
3. Registrar o vermelho esperado, implementar o mínimo, observar o verde,
   refatorar e repetir a regressão. Cada defeito exige teste de regressão.
   Conferir retorno, chamadas, persistência, efeitos proibidos e recuperação.
4. Isolar testes unitários com mocks de processos, relógio, Git, GitHub,
   permissões, arquivos, rede, Podman, provedores, bancos e privilégios.
   Separar integração, smoke, E2E e ensaios reais. Cobrir serviços disponíveis,
   degradados e indisponíveis. Provar ausência de tráfego no modo offline.
5. Validar .ls-lint.yml, MANTIS e ShellCheck. Para Python, seguir
   scan_python_snippet antes da escrita, scan_python_file após a edição,
   correção de achados, Ruff, basedpyright e segurança de projeto offline.
   Para TypeScript aplicar Prettier, ESLint e typecheck configurados.
6. Regenerar e testar o inventário com `python3 scripts/build-inventory.py`
   e `python3 scripts/build-inventory.py --check`. Executar
   `sh tests/run.sh`, `sh .github/scripts/lint-shell.sh` e
   `sh install/verify.sh`. Verificar locks, pins, instalação limpa,
   atualização, desinstalação e restauração em ambientes descartáveis.
7. Vincular requisito, ID de teste, evidências antes e depois, revisão,
   PR, SHA integrado e release. Resultados pulados, indisponíveis ou
   inconclusivos permanecem pendentes. Não integrar revisão com regressão,
   segredo exposto, mudança de escopo ou perda de configuração.

### Matriz mínima do toolkit

| ID | Sucesso | Exceção A | Exceção B |
| --- | --- | --- | --- |
| T01 | Simulação sem mutações | Raiz inválida | Deployment desconhecido |
| T02 | Instalação íntegra | Digest divergente | Permissão insuficiente |
| T03 | Upgrade idempotente | Estado corrompido | Gravação interrompida |
| T04 | Instalação de hooks | hooksPath ambíguo | Destino fora da raiz |
| T05 | Pre-commit valida índice | Segredo preparado | Nome inválido |
| T06 | Commit-msg aceita mensagem | Entrada ausente | Formato proibido |
| T07 | Pre-push valida todos os objetos | Ref inválida | Segunda ref reprovada |
| T08 | Post-merge confere instalação | Política incompatível | Dependência ausente |
| T09 | Post-checkout confirma origem | Worktree não autorizado | Hook adulterado |
| T10 | Executor consolida resultados | Processo ausente | Tempo excedido |
| T11 | Execução paralela | Tarefa falha | Escrita concorrente |
| T12 | Cache corresponde à entrada | Lock alterado | Resultado truncado |
| T13 | Migração conserva personalizações | YAML desconhecido | Backup impossível |
| T14 | Reinstalação local | Template legado reintroduzido | Versão futura |
| T15 | Desinstalação restaura estado | Backup inválido | Alteração posterior |
| T16 | Perfil persiste | Reversão incompleta | Escape por link |
| T17 | Perfil restrito mantém diagnóstico | Escrita indevida | Execução privilegiada |
| T18 | MANTIS aceita caminho e conteúdo | Nome inválido | Política ilegível |
| T19 | Serena ativa projeto | Registro obsoleto | Raiz ambígua |
| T20 | ast-grep encontra padrão | Servidor indisponível | Registro inválido |
| T21 | Similaridade encontra duplicidade | Alvo inválido | Destino sem permissão |
| T22 | Seleção do PAT pelo remoto | Chave ausente | URL de push cruzada |
| T23 | Arquivo privado permanece local | Exemplo público ocultado | Arquivo vizinho excluído |
| T24 | Ambiente de filho isolado | Token herdado por hook | Token presente no build |
| T25 | Fetch atualiza refs | Falha de rede | Remoto divergente |
| T26 | Pull avança main | Divergência local | Alteração conflitante |
| T27 | Commit seletivo válido | Arquivo privado no índice | Caminho fora do escopo |
| T28 | Push publica SHA esperado | Acesso recusado | Atualização não linear |
| T29 | PR corresponde à base e head | Base incorreta | PR duplicado |
| T30 | Status confiável publicado | SHA obsoleto | Emissor sem permissão |
| T31 | Merge revisado autorizado | Check pendente | Head alterado após revisão |
| T32 | Limpeza após integração | Branch protegida | Novo trabalho na branch |
| T33 | Segurança offline | Base vencida | Rede não isolada |
| T34 | Relatório sanitizado | Destino indisponível | Sentinela sensível |
| T35 | Recuperação de configuração | Arquivo adulterado | Restauração interrompida |
| T36 | Integração externa disponível | Resposta inválida | Indisponibilidade total |
| T37 | Upgrade pela conta alvo | Conta divergente | Dependência de sistema ausente |
| T38 | Plano sem APT | Prefixo ausente | Perfil incompatível |

### Terminal e relatórios

Aplicar as regras a todo código que produza mensagens, inclusive instaladores,
scripts legados, bibliotecas, testes, hooks e tratamento de erros. Mostrar
apenas o resumo final. Cada mensagem humana identifica nível, resultado ou
causa e ação concreta sob `Próximo passo:`. Suprimir traceback completo,
expansões de comandos, variáveis privadas e saída bruta dos processos filhos.
Preservar códigos de retorno e stdout de protocolos JSON, Git e MCP.

```text
[LOG] Índice validado. Próximo passo: prossiga com o commit.
[AVISO] Provedor indisponível. Próximo passo: valide o modo local e repita o cenário online.
[ERRO] Nome inválido em scripts. Próximo passo: ajuste o caminho conforme .ls-lint.yml e repita o teste.
```

Testar falhas de inicialização, ANSI, Unicode, multilinha, sinais, timeout e
falha do próprio relatório. Produzir Markdown e JSON privados, por execução,
em `.report/validation/` e consolidar evidências operacionais em
`/opt/Framey/reports/`. Incluir data UTC, repositório, base, SHA, política,
ferramentas, versões, plataforma, duração, modo de rede, resultado por ID,
contagens, exceções cobertas, omissões, próxima ação e prova de recuperação.
Não armazenar traces completos. Impedir colisões, links e escrita fora da raiz.

## Framey

Trabalhar como orca em `/opt/Framey/workspaces`. Os únicos repositórios
autorizados para o PAT do Framey são Aneety/framey, Aneety/framey-agents,
Aneety/framey-backend, Aneety/framey-devops, Aneety/framey-qa,
Aneety/framey-sspa e Aneety/framey-website.

- Confirmar identidade, alterações e branch de cada clone. Fazer fetch com
  prune e pull por avanço rápido da main em paralelo nos clones aptos antes
  de desenvolver. Preservar trabalho local e os clones em /srv/workspaces.
- Atualizar caminhos antigos nas configurações de Codex, Serena, ast-grep,
  toolkit, MANTIS, similaridade e hooks pelo instalador. Conferir os slugs,
  diagnósticos e edição por checkout, inclusive recusas fora do escopo.
- Revalidar os E501 em framey-backend/scripts, abrangendo contracts, db,
  framey_core, logto, pilot, single_uid, stack, test_openapi e test_stack.
  Preservar semântica de textos, SQL e URLs. Repetir diagnósticos de scripts,
  pilot e e2e nos clones correspondentes.
- Versionar em framey-devops os contêineres dedicados Podman rootless para
  Caddy, Kong, frontend Single-SPA, BFF, APIs, Logto, PostgreSQL, RabbitMQ e
  workers. Separar redes, dados, credenciais e administração. Não instalar
  Docker ou Caddy no host nem usar NGINX independente.
- Usar exclusivamente https://framey.aneety.com.br. Caddy termina TLS e
  persiste certificados. Kong roteia contextos. Validar DNS, portas 80 e
  443, firewall, limites rootless e persistência da conta. Registrar qualquer
  intervenção de sistema indispensável com comando reversível e usuário.

| Caminho | Aceite público |
| --- | --- |
| / | Shell Single-SPA, recursos, atualização direta de rota e 404 |
| /auth e /auth/login | Início do login Logto no domínio único |
| /auth/callback | Estado, código e retorno permitido antes de abrir sessão |
| /auth/session e /auth/logout | Cookies protegidos, expiração e encerramento |
| /oidc/ | Descoberta, issuer, chaves e recursos de interface sob os prefixos reais |
| /api/v1/ | Contratos, autorização e isolamento entre usuários |
| /openapi/ | Documentação coerente com as operações vigentes |
| /health/ | Saúde mínima sem divulgar segredos nem topologia |

Validar precedência, barras finais, headers de proxy e redirecionamentos.
Preparar usuário Logto de privilégio mínimo para login real com navegador
limpo. Manter a credencial aleatória somente em
`/opt/Framey/shared/credentials/logto-test.env`, modo 0600 para orca.
Documentar rotação e revogação. Conferir interfaces, idiomas e operações
pelo inventário vigente. Endereços usam modo local por padrão e provedor
HTTPS compatível com Nominatim quando configurado. Registrar pendência
online se faltar provedor.

Em /opt/Framey implementar pré-verificação, build, deploy, consulta pontual,
testes, backup, recuperação e rollback. Usar releases/ para versões imutáveis
com SHAs e digests, shared/ para estado, backups/ para cópias privadas e
reports/ para evidências. Excluir PATs. Salvar dados, configurações e versão
de esquema antes de migrar. Restaurar em área isolada, comparar integridade,
medir tempo de recuperação e janela de perda de dados. Impedir reversão
destrutiva em esquema incompatível. Ensaiar a release anterior.

| ID | Sucesso por serviço, rota ou comando | Exceção A | Exceção B |
| --- | --- | --- | --- |
| F01 | Deploy repetível | Imagem divergente | Falha de migração |
| F02 | TLS válido | Certificado inválido | Porta indisponível |
| F03 | Kong encaminha contexto | Prefixo semelhante | Upstream indisponível |
| F04 | Login e callback | Estado inválido | Código reutilizado |
| F05 | Sessão e logout | Cookie adulterado | Sessão expirada |
| F06 | Descoberta OIDC | Issuer divergente | Chave desconhecida |
| F07 | Operação de API | Entrada inválida | Acesso de outro usuário |
| F08 | Persistência transacional | Conflito de integridade | Banco indisponível |
| F09 | Entrega idempotente | Mensagem duplicada | Broker indisponível |
| F10 | Navegação Single-SPA | Recurso ausente | Falha de aplicação |
| F11 | Busca de endereço | Timeout | Resposta malformada |
| F12 | Operação offline | Saída externa tentada | Dado local ausente |
| F13 | Backup consistente | Espaço insuficiente | Exportação incompleta |
| F14 | Restauração isolada | Cópia corrompida | Destino de produção indevido |
| F15 | Rollback | Esquema incompatível | Release ausente |
| F16 | Conta de teste | Papel excessivo | Arquivo com permissão aberta |
| F17 | Saúde e smoke públicos | Serviço degradado | Resposta com dados internos |

## Encerramento

Distinguir planejamento, implementação, validação, reprovação, bloqueio,
aprovação, integração e conclusão. Cada entrega registra mudanças, testes
positivos e negativos, comandos reproduzíveis, ambiente, evidências, pendências
e responsável. Uma parcela pode ser integrada quando cumprir seus próprios
aceites sem depender de trabalho incompleto. O encerramento integral exige
a validação operacional do toolkit, de cada consumidor e do domínio público,
com recuperação comprovada.
