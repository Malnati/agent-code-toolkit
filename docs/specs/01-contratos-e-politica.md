# Spec 01 — Contratos e política de roteamento

**Estado:** baseline de implementação. Nenhum requisito abaixo é declarado
implementado por este documento. [Instruções](../../AGENTS.md) ·
[Instalação e aceite](02-instalacao-e-aceite.md) · [Matriz](matriz-de-aceite.md).

## Entrada e classificação

- **IN-01 — Captura anterior ao turno.** No perfil gerenciado, toda entrada do
  Orca recebe `schema_version`, `request_id`, origem, tipo de evento, sessão,
  workspace autorizado, carimbo UTC e referência protegida ao conteúdo.
  Handoffs, anexos e callbacks têm identidade própria e vínculo com o pai.
  A referência mantém o original intacto; não copie texto para o log. Grave o
  registro de entrada antes de liberar efeitos. Deduplicação usa o ID da
  origem no escopo da sessão; repetição com conteúdo divergente é erro de
  integridade, não uma nova execução.
- **IN-02 — Integração obrigatória.** Valide o ponto de entrada existente
  contra a versão do Orca pareado, incluindo retomadas e handoffs. Se o
  ponto não cobrir a matriz, implemente adaptação mínima em PR separado no
  Orca apenas para registrar, encaminhar e correlacionar. O `PreToolUse`
  MANTIS fiscaliza propostas de chamadas; `UserPromptSubmit`, quando
  comprovado no runtime, complementa a evidência de submissão. Nenhum dos
  dois substitui a captura de entrada. MCP consultivo pode expor o roteador
  ao Codex, mas uma chamada voluntária não satisfaz IN-01.
- **CL-01 — Operações estruturadas.** O toolkit faz triagem preliminar a
  partir do envelope. O Codex interpreta o original e fornece uma ou mais
  operações com `operation_id`, intenção, categoria, ação, workspace,
  alvos tipados, efeito (leitura/escrita), restrições, pré-condições e
  contrato de saída. O toolkit valida e classifica cada operação, sem
  substituir a interpretação do Codex. Anexos e parâmetros não concedem
  autorização. Identificadores de workspace e permissões vêm do ambiente
  confiável, não de texto fornecido pelo usuário.
- **CL-02 — Ambiguidade.** Se a incerteza muda alvo, alcance, efeito ou
  potencial destrutivo, retorne `clarify` com pergunta concreta, sem
  encaminhar a mutação. Inspeção autorizada que não amplia o pedido pode
  continuar. Ausência de rota para um pedido claro não é ambiguidade.

## Catálogo e decisão

### Contrato da fatia vertical (W1)

Cada registro carrega `schema_version`; versões não reconhecidas não liberam
escrita. Os campos abaixo são interfaces a implementar, não uma API instalada.

| Registro | Campos e fonte |
| --- | --- |
| Entrada | `request_id`, chave do evento de origem, `parent_request_id` quando derivado, tipo, sessão, workspace, timestamp UTC, referência protegida. Sessão, identidade e workspace vêm da integração Orca. |
| Operação | `request_id`, `operation_id`, ação, categoria, efeito pedido, alvos tipados, restrições, pré-condições e contrato de saída. O Codex propõe; o toolkit valida. Identidade e autorização não vêm dos parâmetros. |
| Decisão | IDs de correlação, versão do catálogo e da política, estado RT-02, candidatas com motivos de exclusão, ID escolhido quando aplicável e primeiro critério decisivo. Nenhum desses campos autoriza execução por si só. |
| Despacho | IDs de correlação, capacidade, efeito, referência ao alvo validado, versão observada da política e chave de idempotência para mutações. Persista antes de chamar o adaptador. |
| Resultado | IDs de correlação, estado EV-01, horário e referências saneadas ao estado observado; não copie saída bruta da ferramenta. |

O escopo da chave de evento é origem + sessão; a identidade do evento e o
vínculo com o pai são imutáveis. Reentrega idêntica recupera o pedido original;
divergência não cria nova tentativa. A ordem é entrada persistida → decisão →
despacho → resultado → relatório. Uma decisão sem despacho pode terminar em
`clarify`, `denied` ou `error`; não invente um despacho para completar a
cadeia. `fallback` é decisão de roteamento: se executado, exige despacho na
rota autorizada e o mesmo recibo de resultado das outras rotas.

W1 limita as ações a busca estrutural (via ast-grep), leitura literal em
fallback autorizado e criação exclusiva de um arquivo de fixture, sem
sobrescrita nem execução de comandos. Registre a negativa separadamente do
sucesso da fixture. Escrita de fixture é um recurso tipado, não uma nova
permissão genérica; resolve alvo sob a raiz autorizada e verifica o escopo
novamente no efeito. Escrita com despacho persistido e resposta perdida
permanece desconhecida até observação independente. Use a mesma chave para
consultar o resultado; na ausência de confirmação, não repita a mutação.

### Regras do seletor

- **RT-01 — Seleção determinística.** O catálogo versionado declara, por
  capacidade, operações, compatibilidade, efeito, escopo, pré-requisitos,
  autorização exigida, disponibilidade e estimativas de confiabilidade,
  latência e custo. Filtre primeiro por operação, compatibilidade,
  disponibilidade confirmada, efeito e política. Entre elegíveis, ordene
  por adequação funcional, menor privilégio/alcance, maior confiabilidade,
  menor latência, menor custo e ID estável. Métrica ausente é desconhecida
  e fica depois de valor conhecido no mesmo critério; não vale zero.
  Registre candidatas, exclusões, versões e primeiro critério decisivo.
- **RT-02 — Degradação.** Resultados possíveis: `recommend`, `fallback`,
  `clarify`, `denied` e `error`. Sem rota, devolva `fallback` e oriente o
  Codex a continuar apenas pelo fluxo padrão autorizado. Erro/timeout do
  seletor não cria permissão nem apaga o registro de entrada; leituras já
  autorizadas podem seguir pela política, com lacuna registrada. Política
  indisponível ou integridade não comprovada impede mutação. `denied` é
  reservado a política explícita, inclusive limites impostos pelo ambiente.
- **RT-03 — Catálogo inicial.** Use ast-grep para busca estrutural, Serena
  para símbolos/referências, busca textual nativa para literais, scanners
  Python por escopo e gates conforme linguagem/artefato registrados em
  [manifest/mcp.json](../../manifest/mcp.json). Para transformações e ciclo
  de desenvolvimento, prefira edição, ferramentas do projeto e instalador
  existentes; para filesystem e Git, use as rotas tipadas e wrappers
  autorizados. Registro ou instalação não equivale a capacidade disponível.
  Não invente alternativa equivalente para um controle obrigatório.

## Execução, proteção e rastreabilidade

- **EX-01 — Efeito e escopo.** Codex executa usando a capacidade selecionada.
  Controle de permissão é independente da recomendação. Na VPS, até o
  fallback de escrita exige recurso tipado do toolkit, que revalida usuário,
  workspace e parâmetros antes do efeito; não aceite shell arbitrário como
  adaptador genérico. Inspeção não pode promover efeito para escrita.
  Resolva caminhos dentro da raiz, revalide no momento do efeito e recuse
  escapes por symlink, hard link ou troca concorrente. Sem sobrescrita,
  remoção, publicação ou reescrita de histórico por inferência.
- **EX-02 — Recuperação.** Uma operação com efeito precisa de chave de
  idempotência vinculada a pedido, operação e alvo. Se a resposta se perder
  após despacho, consulte recibo e efeito antes de retentar; não reenviar
  uma mutação de resultado incerto. Preserve trabalho humano, limites de
  tempo e fluxo de privilégio. Nenhum recurso assume root implicitamente.
- **EV-01 — Recibo correlacionado.** Grave eventos de entrada, decisão,
  despacho e resultado com IDs de pedido/operação, versões e tempos.
  A decisão contém classificação, candidatas, escolha e motivo; o resultado
  distingue encaminhado, fallback, erro, negado, confirmado e efeito
  desconhecido. Associe refs, hashes, metadados ou evidência saneada do
  efeito observado. Ausência de evidência não vira sucesso. Separe fatos
  observados de inferências; não grave conteúdo bruto ou segredo.
- **EV-02 — Orientação.** Cada mensagem de operação inclui nível,
  ocorrência, causa observável e `Próximo passo:`. Para ambiguidade, dê a
  pergunta ou reformulação mínima; para política, dê somente uma alternativa
  autorizada ou explique que não existe. Um bloqueio evitável abre revisão
  de todos os emissores aplicáveis da mesma família de efeito, com teste de
  regressão e casos vizinhos para evitar ampliação de permissões.
