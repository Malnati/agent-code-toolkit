# W1-ENTRADA — Fronteira Orca/Codex

**Estado:** componente local de admissão exercitado com fixtures. **IN-02 e
X-01 não validados no Orca pareado**; IN-01 não está ativo no fluxo real. Esta
entrega não congela W1, não altera instalações e não libera W1-ROTA/W1-EFEITO.

## Mapa de fonte, não prova pareada

O status do ambiente pareado informou `1.4.299`, sem SHA de build. A
referência abaixo é a tag pública `v1.4.299` no commit `b6a24704a9b6c1449045e8c37a91cd07b0c4f848`;
correspondência com o binário remoto ainda não demonstrada. O cliente desktop
local informou `1.4.301`; não inferimos que a versão do cliente determine a
do host ou seus caminhos ativos.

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

## Contrato de integração da fixture

- [Biblioteca de admissão](../src/orca_intake/intake.py), sem registro
  no inventário distribuído, no instalador ou como MCP. A integração **ainda precisa** ser
  feita em PR separado no Orca. O componente não classifica nem autoriza.
- O adaptador injeta `Context` a partir do contexto autenticado e do workspace
  autorizado, nunca do conteúdo. A origem identifica o namespace estável do
  produtor; IDs são opacos e não carregam nomes de arquivo ou prompts.
- O adaptador valida o acesso ao objeto imutável e ao pai antes de chamar a
  biblioteca. Passa referência opaca `object:<id>` e uma impressão digital
  autenticada, estável por reentrega, em 64 hexadecimais minúsculos. A chave
  e a resolução do original ficam fora do journal. O componente não recebe
  conteúdo bruto e não valida por si só a custódia do objeto.
- Anexo, handoff e callback precisam de pai registrado no mesmo workspace;
  anexo e callback também na mesma sessão. Handoff pode cruzar sessões no
  mesmo workspace, se o adaptador autorizou a relação. Uma reentrega usa
  a mesma chave (origem, sessão, ID do evento), referência e vínculo.
- `Journal.deliver` só chama o consumidor se a transação fez a primeira
  inserção. A base SQLite vive num diretório privado e canônico, local ao
  host e preparado pelo operador do serviço. A biblioteca não cria o
  diretório, nem expõe porta ou credencial.
- Entre o commit e o efeito pode haver interrupção: a repetição ainda não
  reenvia. O recibo devolve identidade, não confirma entrega. Resultado
  incerto exige reconciliação independente; não crie novo ID para rearmar
  o mesmo efeito.
- A fixture cobre cada tipo com ordem, repetição, divergência, gravação
  interrompida e concorrência. Também cobre vínculos inválidos, envelope
  inválido, diretório não privado e perda da resposta do consumidor. Consulte
  [os testes](../tests/test_orca_intake.py).

**Próximo passo:** confirmar SHA e proveniência do host pareado e identificar
o repositório gravável que produz seu artefato. No PR separado, ligar as
entradas (inclusive anexo pai/filho antes de qualquer consumo) ao registro
obrigatório e correlacionar produtor, commit e consumidor por ID. Rodar
X-01 apenas em workspace descartável autorizado; não substituir a prova
pareada por fixture, chamada voluntária ou versão exibida no status.
