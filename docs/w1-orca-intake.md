# W1 — Registro de proveniência do host Orca pareado

**Escopo:** este registro identifica o artefato do **host Orca instalado e
pareado** com o cliente local. O `agent-code-toolkit` não é o artefato pareado:
seu `HEAD`, remoto, tags e releases não identificam o build do host.

Uma referência de código pública pode orientar a análise, mas não é prova do
que foi instalado. **Uma tag pública ou a versão reportada, sozinha, não prova
a revisão instalada.**

## Registro preenchível

Preencha com informação observada ou documentada, não inferida. Mantenha
`não definido` em cada dado ausente. Use identificador opaco para o host e
links sem credenciais. Não inclua segredos, dados de pareamento nem conteúdo
bruto de sessões ou anexos.

| Campo | Valor | O que registrar |
| --- | --- | --- |
| `data_hora_utc` | não definido | Instante da coleta em UTC. |
| `host_identificador_opaco` | não definido | Identificador que permita correlacionar o host sem expor sua identidade. |
| `artefato_tipo` | não definido | Tipo do artefato do host, como binário, pacote ou imagem. |
| `artefato_id_ou_digest` | não definido | Identificador imutável ou digest do artefato efetivamente instalado no host pareado. |
| `artefato_como_obtido` | não definido | Método e origem da coleta do ID/digest no host pareado. |
| `versao_reportada` | não definido | Versão exibida pelo host, não a do cliente local. |
| `como_obtida` | não definido | Origem da versão reportada pelo host. |
| `host_orca_source_repo` | não definido | URL canônica do repositório autorizado a gerar o build do host. Se não for `stablyai/orca`, identifique explicitamente o repositório efetivo. |
| `host_orca_ref` | não definido | SHA completo do commit-fonte ou tag/release com link que permita confirmar o commit correspondente. |
| `links_proveniencia` | não definido | Links para registros auditáveis de CI, release, atestado, manifesto ou instalação que liguem o ID/digest instalado ao repositório e à revisão. |
| `verificacao_realizada` | não definido | O que foi comparado, qual evidência foi consultada e se o mesmo ID/digest consta na coleta e no registro de origem. |
| `status` | não definido | Classificação após a revisão: `verificavel` ou `nao_verificavel`. |
| `motivo_bloqueio` | não definido | Se `nao_verificavel`, indique o elo ausente, inacessível ou divergente. |
| `responsavel_repo_homologacao` | não definido | Se `nao_verificavel`, identifique quem controla o repositório do host para homologação. Se desconhecido, mantenha `não definido` e solicite a identificação ao operador do pareamento. |

## Critério de decisão

- **`verificavel`:** a coleta identifica o artefato instalado no host pareado
  e a evidência auditável liga **o mesmo ID/digest** ao repositório canônico
  autorizado e à revisão que gerou o build.
- **`nao_verificavel`:** falta algum elo, a evidência não pode ser conferida
  ou o ID/digest do registro não corresponde ao instalado. Preencha
  `motivo_bloqueio` e indique o responsável pela homologação do repositório.

Proveniência verificável identifica a origem do build. Não comprova, por si
só, o comportamento de sessão nova ou retomada, anexo, handoff ou callback.
Consulte o [procedimento de pareamento W1](install.md#w1-proveniencia-e-pareamento).

## Mapa técnico de W1-ENTRADA

**Referência pública, não prova do host pareado.** O mapa usa o código da
[tag pública `v1.4.299` de `stablyai/orca`](https://github.com/stablyai/orca/tree/b6a24704a9b6c1449045e8c37a91cd07b0c4f848).
Os links fixam a revisão consultada, não identificam a versão, o SHA ou o
digest do host pareado, nem demonstram quais caminhos estão ativos nele.

**Estado:** a [biblioteca de admissão](../src/orca_intake/intake.py) foi
exercitada apenas com [fixtures locais](../tests/test_orca_intake.py). IN-01
não está ativo no fluxo real; IN-02 e X-01 não foram validados no Orca pareado.
Isso não congela W1 nem libera W1-ROTA/W1-EFEITO.

| Entrada | Produtor e identidade candidata | Ponto observado na fonte da tag | Consumidor |
| --- | --- | --- | --- |
| Sessão nova | [Criação estruturada](https://github.com/stablyai/orca/blob/b6a24704a9b6c1449045e8c37a91cd07b0c4f848/src/main/runtime/rpc/methods/structured-sessions/creation/structured-agent-session-create-handler.ts) com envelope de operação, workspace resolvido e primeiro envio. | A reserva/criação passa o primeiro envio ao host. A [admissão de envio](https://github.com/stablyai/orca/blob/b6a24704a9b6c1449045e8c37a91cd07b0c4f848/src/main/native-chat/agent-session-journal/journal-sql-send-admission.ts) é escopada por sessão e usa `clientMessageId`; isso não é o registro W1. | [Abertura da thread](https://github.com/stablyai/orca/blob/b6a24704a9b6c1449045e8c37a91cd07b0c4f848/src/main/codex/structured/threads/codex-structured-thread-open.ts) e [primeiro turno](https://github.com/stablyai/orca/blob/b6a24704a9b6c1449045e8c37a91cd07b0c4f848/src/main/codex/structured/turns/codex-structured-turn-start.ts). |
| Retomada | Criação estruturada com `resumeFrom` ou [retomada após reinício](https://github.com/stablyai/orca/blob/b6a24704a9b6c1449045e8c37a91cd07b0c4f848/src/main/runtime/rpc/methods/structured-sessions/conversation/structured-agent-session-restart-resume.ts); ID da operação e identidade da nova aquisição. | Estado/recibo de retomada não equivale à entrada W1. A adaptação deve distinguir reabrir uma visualização de retomar a execução. | `thread/resume`, seguido de eventual `turn/start` ou [`turn/steer`](https://github.com/stablyai/orca/blob/b6a24704a9b6c1449045e8c37a91cd07b0c4f848/src/main/codex/structured/turns/codex-structured-turn-steer.ts). |
| Anexo | [Upload estruturado](https://github.com/stablyai/orca/blob/b6a24704a9b6c1449045e8c37a91cd07b0c4f848/src/main/runtime/rpc/methods/structured-sessions/attachments/structured-agent-session-attachments.ts); `uploadId` vinculado ao ID do envio pai. | [Custódia do anexo](https://github.com/stablyai/orca/blob/b6a24704a9b6c1449045e8c37a91cd07b0c4f848/src/main/native-chat/agent-session-attachments/agent-session-attachment-claims.ts) associa upload e sessão. Gravar upload isolado não prova que o vínculo W1 antecede o consumo. | Entradas do provedor no turno ou na resposta associada. |
| Handoff | [Despacho de coordenação](https://github.com/stablyai/orca/blob/b6a24704a9b6c1449045e8c37a91cd07b0c4f848/src/main/runtime/orchestration/coordinator/dispatch/coordinator-task-dispatch.ts) usa `dispatch.id`; caminho estruturado também tem `operationId` em [sendAgentTurn](https://github.com/stablyai/orca/blob/b6a24704a9b6c1449045e8c37a91cd07b0c4f848/src/main/runtime/orchestration/turn-delivery/send-agent-turn.ts). | [Host estruturado ou escritor de terminal](https://github.com/stablyai/orca/blob/b6a24704a9b6c1449045e8c37a91cd07b0c4f848/src/main/runtime/orchestration/turn-delivery/send-agent-turn.ts): não presumir convergência no journal do chat. | Provedor do chat ou entrada PTY, conforme superfície. |
| Callback | Variante localizada: [resposta a pergunta/aprovação](https://github.com/stablyai/orca/blob/b6a24704a9b6c1449045e8c37a91cd07b0c4f848/src/main/runtime/rpc/methods/structured-sessions/conversation/structured-agent-session-prompt-response.ts); operação, item e revisão correlacionam a resposta. | `respondToPrompt` é separado de `send`; verificar a persistência da resposta e registrar a relação com a entrada pai antes de liberar resposta ao provedor. Outros callbacks não foram comprovados. | [Resposta à solicitação pendente do Codex](https://github.com/stablyai/orca/blob/b6a24704a9b6c1449045e8c37a91cd07b0c4f848/src/main/codex/structured/prompts/codex-structured-prompt-replies.ts), não necessariamente um novo turno. |

O [RPC de terminal](https://github.com/stablyai/orca/blob/b6a24704a9b6c1449045e8c37a91cd07b0c4f848/src/main/runtime/rpc/methods/terminal/terminal-send-method.ts)
é mais uma superfície fora do journal estruturado. A adaptação no Orca deve
cobrir cada superfície gerenciada ou recusá-la nesse perfil antes da entrega.
Um hook no provedor ou no `turn/start` perderia, por exemplo, uma resposta
a uma solicitação pendente. Não basta usar o journal existente como se
provasse todos os caminhos.
