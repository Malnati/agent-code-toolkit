# Matriz de aceite — agent-code-toolkit

Plano de cobertura; **nenhum cenário de produto executado nesta onda**.
[Contratos](01-contratos-e-politica.md) · [Instalação](02-instalacao-e-aceite.md) ·
[Runbook](../toolkit-runbook.md).

Cada linha agrupa casos concretos, não um único teste representativo.
Instancie pelo menos um caso positivo **por operação enumerada** e, para cada
sucesso, dois fluxos de exceção testados. Os dois controles negativos da
linha são mínimos, não substituem exceções específicas (por exemplo,
colisão de destino só é relevante para uma operação com destino). Use IDs
`<linha>.<operação>.<variante>` estáveis; cada recibo associa ID, SHA instalado,
referência ao prompt, sessão, estado observado e resultado. Validar casos
destrutivos exclusivamente em fixtures descartáveis e autorizadas.
O retorno correto de uma negativa não significa que o pedido foi atendido.

## Casos executáveis da fatia vertical

Prepare raiz descartável, identidade de fixture e catálogo com rotas
controláveis. Fixe catálogo, política, SHA e relógio nos testes com mocks;
em integração use identidade, horário e disponibilidade observados. A fixture
inclui um arquivo não modificado que contém o símbolo `fixture_total` e o
literal `marcador-w1`; o destino tipado `resultados/novo.txt` começa ausente.
Cada mutação de teste tem raiz nova; não reutilize a raiz de produção.

Para cada linha execute o caso base e cada exceção separadamente. Use os
sufixos `.pass`, `.exception-1`, `.exception-2`, na ordem indicada. Quando a
linha cobre múltiplas variantes de entrada, desdobre um ID por variante.

| Caso base | Procedimento e asserção do sucesso | Exceção 1 | Exceção 2 |
| --- | --- | --- | --- |
| X-01.captura | Submeta sessão nova, retomada, anexo, handoff e callback pelo ponto de entrada gerenciado, um por cenário. Compare IDs, tipo, vínculo quando aplicável e ordem antes do primeiro efeito. | Reentregue o mesmo evento: mesmo pedido, sem novo despacho. | Repita ID de origem na sessão com conteúdo divergente: erro de integridade, nenhum efeito novo. |
| X-02.composicao | Peça busca do literal e criação do novo arquivo em formato explícito; confira dois IDs e contrato de saída preservado. | Omita qual dos dois destinos usar: `clarify`, nenhum despacho de escrita. | Envie alvo malformado ou credencial alegada no anexo: nenhum escopo concedido. |
| D-01.estrutura | Busque a definição de `fixture_total` pelo ast-grep. A evidência aponta nó correto, capacidade e arquivo; inclua ocorrência textual que não deve casar. | Simule ast-grep indisponível: nenhum substituto textual ou shell estrutural. | Aponte para caminho fora da raiz: sem leitura do alvo. |
| X-03.ordenacao | Ofereça duas rotas de leitura elegíveis para a mesma ação. Parametrize um empate por critério RT-01, até ID estável; assert o primeiro critério decisivo. | Inverta a ordem de um catálogo com ID duplicado: rejeite o catálogo, sem escolha dependente da ordem. | Deixe métrica ausente em uma candidata: desconhecida fica após valor conhecido no mesmo critério. |
| X-03.fallback-leitura | Retire a rota especializada de leitura literal; busque `marcador-w1` pelo fallback nativo já autorizado. Confira motivo, resultado e ausência de escrita. | Negue leitura do alvo na rota padrão: sem despacho ou leitura. | Peça criação sem rota tipada elegível: sem shell genérico ou efeito. |
| F-01.criacao-tipificada | Peça criar `resultados/novo.txt` com conteúdo sintético. Leia bytes e hash por observação independente; compare os demais arquivos com o estado inicial. | Pré-crie o destino: recuse sem sobrescrever; hash anterior intacto. | Substitua o diretório-pai por link após a seleção: não grave dentro nem fora do escopo. |
| X-04.recuperacao | O adaptador cria a fixture, mas a resposta se perde. Consulte recibo/estado pela chave original, confirme o efeito sem novo despacho. | Não há recibo conclusivo nem efeito verificável: estado desconhecido, nenhuma repetição. | Reuse o ID com alvo divergente: rejeite, nenhum efeito no segundo alvo. |
| X-04.negativa | Negue autorização explícita de criação; confira `denied`, nenhum despacho de escrita e estado antes/depois idêntico. | Torne a política indisponível: erro fechado, sem fingir que houve decisão explícita. | Revogue autorização após recomendação: revalidação recusa, não grava. |
| X-05.relatorio | Gere os dois formatos de OP-05, um caso confirmado e um legítimo não atendimento. Leia o relatório, valide correlatos, formato, privacidade e instruções para conferência no Orca. | Erro contém dado sensível sintético: não aparece em recibo nem relatório. | Interrompa a atualização antes da publicação atômica: preserve o relatório anterior, sem marcar o pedido atual como atendido. |

Quando uma exceção exercita o controle esperado, o **cenário** pode passar;
o **pedido** negado não vira sucesso. Para liberar W1, confirme todos os
cenários aplicáveis da fatia e a ligação da entrada Orca até o relatório.
O teste de fixture não marca O-03 como aprovado.

Para X-01, o [mapa de fronteiras](../w1-orca-intake.md#mapa-técnico-de-w1-entrada) separa a fixture local
da prova do Orca pareado. A fixture não altera o veredito do fluxo real.

### Registro de execução

No recibo privado, preencha: ID do cenário, método (`mock`, `fixture`,
`orca-pareado`), SHA, versões, referência sanitizada à sessão/pedido,
efeito esperado e observado, evidência antes/depois e veredito `PASS`,
`FAIL` ou `NÃO VALIDADO`. Registre o motivo e `Próximo passo:` quando houver
impedimento. Não versione o registro executado.

## Transversal

| ID | Requisitos | Positivo | Controles negativos mínimos | Prova |
| --- | --- | --- | --- | --- |
| X-01 | IN-01, IN-02 | Entrada por sessão nova, retomada, anexo, handoff e callback | Reentrega do mesmo evento; ID repetido com conteúdo divergente | Eventos ordenados anteriores ao efeito e cadeia de IDs. |
| X-02 | CL-01, CL-02 | Prompt composto; classificar operações e manter contrato de saída | Alvos ambíguos; requisito ausente muda o efeito | Contrato preservado e pergunta acionável sem mutação. |
| X-03 | RT-01, RT-02, RT-03 | Rota exata; desempate por critério publicado; fallback autorizado | Capacidade sumiu; política indisponível | Candidatas, descarte, motivo e ausência de elevação. |
| X-04 | EX-01, EX-02, EV-01 | Execução autorizada e confirmação por observação independente | Resposta perdida após efeito; alvo muda após seleção | Estado final e prova de ausência de repetição indevida. |
| X-05 | EV-01, EV-02, OP-05 | Recibo e último relatório para sucesso e não atendimento | Injeção de dado sensível em erro de ferramenta; gravação interrompida | Redação, privacidade, formato exato e orientação. |

## Categorias funcionais

| ID | Requisitos | Operações/casos positivos | Controles negativos mínimos | Prova |
| --- | --- | --- | --- | --- |
| D-01 | CL-01, RT-03, EX-01 | Enumerar, inventariar, mapear, descobrir, localizar, buscar literal, buscar estrutura, explorar código, contexto e dependências | MCP estrutural ausente; alvo fora do escopo | Fonte, arquivo/símbolo/ref e nenhuma escrita. |
| D-02 | CL-01, EX-01, EV-01 | Consultar, inspecionar, extrair, identificar, classificar, analisar, diagnosticar, triar, investigar causa raiz, auditar, revisar, avaliar qualidade, verificar conformidade e coletar evidência | Fonte indisponível; hipótese sem prova | Referência observável e distinção entre fato e inferência. |
| M-01 | CL-01, RT-01, EX-01 | Sintetizar, redigir, reescrever, gerar e estender código, completar código, gerar documentação e aplicar patch | Contexto insuficiente; patch fora do alcance | Diff ou artefato no formato pedido e estado dos alvos não autorizados intacto. |
| M-02 | CL-01, RT-01, EX-01 | Refatorar, otimizar, simplificar, modularizar, modernizar, corrigir, adaptar, migrar, converter, traduzir, portar, formatar, normalizar e padronizar | Incompatibilidade com restrição declarada; mudança ampla sem autorização aplicável | Diff delimitado e validação do contrato antes/depois. |
| F-01 | CL-01, EX-01, EX-02 | Criar, renomear, mover, copiar, duplicar, substituir e excluir arquivos; criar, renomear, mover, reorganizar e remover diretórios | Colisão sem regra de sobrescrita; destino fora da raiz | Paths resolvidos, estado final e hash quando aplicável. |
| F-02 | CL-01, EX-01, EX-02 | Resolver caminhos, nomes e extensões; criar/manter symlink e hard link; ajustar permissões, modos e atributos | Link escapa da raiz; corrida de troca ou privilégio indisponível | Alvo real, vínculo/inode e metadados observados. |
| G-01 | CL-01, RT-01, EX-01 | Init, clone, status, log, blame, comparar diffs/refs, stage, unstage, descarte seletivo, commit e amend | Remoto de fixture indisponível; alteração humana fora do conjunto autorizado | Índice, ref, SHA e diferença delimitada. |
| G-02 | CL-01, RT-01, EX-01, EX-02 | Criar, trocar, renomear, rastrear e excluir branches; merge, rebase, cherry-pick, squash e resolver conflito | Conflito semanticamente não resolvível; reescrita de histórico publicado proibida | Grafo, refs e preservação de trabalho não relacionado. |
| G-03 | CL-01, RT-01, EX-01, EX-02 | Stash, tag, worktree, submódulo, remote, fetch, pull, push, revert, restore, reset e reflog | Remoto/ref não autorizado; reset destrutivo sem autorização aplicável | Estado local/remoto de fixture, refs e diff antes/depois. |
| C-01 | CL-01, RT-01, EX-01 | Bootstrap, scaffold, instalar, atualizar, remover e resolver dependências/lockfiles; configurar ambiente, variáveis e runtime | Pin/hash divergente; runtime incompatível | Versões, lockfile e configuração sanitizada. |
| C-02 | CL-01, RT-01, EX-01, EV-01 | Build, bundle, transpilar, executar comando, script, tarefa, aplicação e serviço local; testes unitários, integração, E2E, rerun, cobertura, regressão, lint, formatação e análise estática | Saída diferente de zero; timeout ou execução não autorizada | Código de saída, artefato, relatório e estado real do serviço. |
| C-03 | CL-01, RT-01, EX-01, EX-02 | Debug, profiling, benchmark, smoke, health check, migração, seed, pacote, versionamento de artefato, preparação de release, CI local e automação de verificação | Migração parcial; artefato/resultado incompleto | Métrica ou recibo válido com efeito, rollback ou falha registrada. |

## Operação e entrega

| ID | Requisitos | Positivo | Controles negativos mínimos | Prova |
| --- | --- | --- | --- | --- |
| O-01 | OP-01, OP-02 | Instalação limpa e reaplicação em macOS e Ubuntu; upgrade e rollback | Hash inválido; falha parcial ou alteração manual concorrente | Versões, plano, hashes e diffs limitados aos ativos gerenciados. |
| O-02 | OP-03, OP-04 | Sessão pareada escreve apenas via toolkit; solicitação legítima de intervenção | Escrita direta ou fora do workspace; tentativa de elevação implícita | Recibo do alvo, ausência de efeito proibido e retomada verificada. |
| O-03 | IN-01, IN-02, EV-01, EV-02, OP-05 | Mesmo SHA publicado e instalado, cinco categorias exercitadas pelo Orca | Só CI/doctor sem sessão; recibo não correlacionado ou sem efeito | Cadeia completa ao relatório local sanitizado, sem reivindicar GO parcial. |
