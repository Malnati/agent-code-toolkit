# Runbook — Entrega do perfil Codex/Orca

Este runbook executa a [Spec 02](specs/02-instalacao-e-aceite.md), sem criar
permissões. Use o [AGENTS.md](../AGENTS.md) para responsabilidades e limites,
a [Spec 01](specs/01-contratos-e-politica.md) para decisões e a [matriz de
aceite](specs/matriz-de-aceite.md) para planejar e conferir provas. O escopo é
o perfil gerenciado Codex/Orca, não a remoção de adaptadores legados.

## Fila de trabalho e portas

O líder mantém a fila no Orca. Um retorno encerra a tarefa do worker; **só uma
verificação explícita do líder libera a dependência**, pois a tarefa pode
retornar corretamente com cenários reprovados. Use esta ordem:

| Tarefa | Depende de | Dono e área de escrita | Prova de saída |
| --- | --- | --- | --- |
| W0-CONTRATOS | — | Líder: documentação e referências canônicas | IDs preservados, cada onda com dono, escopo e porta; publicação verificada; nenhuma ativação. |
| W1-ENTRADA | W0-CONTRATOS | Líder: fronteira de entrada e correlação; integração Orca em PR separado se necessária | X-01: identificar produtor, ponto de persistência e consumidor de cada tipo de evento na revisão pareada; provar captura obrigatória, não chamada voluntária. |
| W1-ROTA | W0-CONTRATOS + contrato de W1 congelado | Worker: seletor, catálogo da fatia e fixtures próprios | X-02/X-03: classificação, ordenação, fallback de leitura e negativa; sem editar contratos, instalação ou captura. |
| W1-EFEITO | W1-ENTRADA, W1-ROTA | Líder: executor tipado mínimo, correlação e recibos | X-04/X-05 e fatia da matriz: efeito delimitado, negativa sem efeito, falha após despacho, cadeia e relatório. |
| W2-DESCOBERTA | W1-EFEITO | Worker: adaptadores de descoberta/transformação e seus testes | D-01, D-02, M-01, M-02 preenchidos por operação. |
| W2-DADOS | W1-EFEITO | Worker: adaptadores de filesystem/Git e seus testes | F-01, F-02, G-01 a G-03; estado anterior e preservação comprovados. |
| W2-CICLO | W1-EFEITO e vaga de escrita disponível | Worker: ferramentas declaradas de ciclo e seus testes | C-01 a C-03, incluindo falha parcial sem sucesso falso. |
| W3-DISTRIBUIÇÃO | W2-DESCOBERTA, W2-DADOS, W2-CICLO | Líder: instalador, distribuição e integração compartilhada | O-01; CI no mesmo head, SHA publicado e prefixo isolado instalado com plano verificado. |
| W3-ACEITE | W3-DISTRIBUIÇÃO | Líder: opera prova; revisor Codex: somente leitura | O-02/O-03: revisor confronta a matriz completa com produtor, efeito e recibo independentes, registra lacunas. |

O congelamento de W1 é decisão registrada pelo líder: ações e efeitos da fatia,
interfaces e diretórios exatos, mais versão do contrato usada nos testes.
Não lance W1-ROTA se a descrição do efeito ou a fronteira entre arquivos
ainda depender da implementação de outro worker. O líder é único escritor de
contratos, matriz final, inventário e integração. Cada worker retorna suas
sugestões de matriz no recibo, não edita a tabela compartilhada. Até dois
workers de escrita, sem arquivos de escrita em comum. O escopo na tabela é
orientativo; no brief, use caminhos explícitos da revisão base, inclusive
arquivos novos e testes de titularidade exclusiva.

Consulte o [mapa de fronteiras e a fixture de W1-ENTRADA](w1-orca-intake.md#mapa-técnico-de-w1-entrada).
Use a prova pareada, não a fixture, para encerrar X-01.

## Brief do líder

Preencha todos os campos antes de despachar pelo Orca. Não anexe prompts
brutos, logs, dados reais ou credenciais.

```text
Tarefa e dependências: <ID / portas conferidas>
Requisitos / cenários: <IDs da Spec 01/02 e da matriz>
Base e contrato: <SHA exato / versão / refs>
Ambiente: <local ou alvo autorizado / workspace isolado>
Papel: <implementador de escopo exclusivo ou revisor somente leitura>
Pré-voo: <motor/modelo/esforço / R+I+A / classe / evidência P1–P4>
Pode escrever: <paths exatos ou nenhum>
Não pode escrever: <paths / contratos compartilhados / destinos protegidos>
Operações e efeito: <ação, alvo tipado, autorização prévia, limite>
Testes: <sucessos e duas exceções por sucesso / método de executar>
Prova exigida: <estado antes/depois, refs sanitizadas e negativa sem efeito>
Parada: <contrato divergente, decisão em aberto ou proteção não verificada>
```

Antes de iniciar, execute o pré-voo canônico de agentes, não apenas uma lista
de binários instalados. Sem P1–P4, não despache nem troque de motor; fatie ou
execute em série no líder apenas se o contrato e a autorização permitirem.
Use a skill de orquestração da versão do Orca em execução para iniciar,
receber retornos e conferir a ausência de trabalho ativo; não envie uma
segunda execução quando a primeira tiver liveness desconhecida.

## Retorno e integração

```text
Tarefa e base: <ID / SHA>
Estado: <pronto / parcial / bloqueado>
Commit e paths: <SHA / lista ou nenhum>
Cenários: <ID / resultado PASS, FAIL, NÃO VALIDADO / evidência>
Antes/depois: <metadados verificáveis e refs privadas sanitizadas>
Limites: <o que não foi testado; risco ou efeito desconhecido>
Impedimento: <nível / ocorrência / causa observável>
Próximo passo: <ação autorizada ou pergunta concreta>
```

1. Confira base, diff e escopo; valide os cenários na revisão integrada.
   Preserve alterações humanas. Pedido ambíguo, falha de política ou efeito
   desconhecido não passam para a fila de sucesso.
2. Publique só após validação na mesma revisão. Registre SHA do squash e
   sincronização e aplique as regras de fechamento; não trate PR aberto como
   publicação. Nenhuma ativação em W0.
3. W3 usa o instalador oficial e a rota remota autorizada da Spec 02.
   A prova começa pelo Orca pareado, não por CLI direta ou por teste MCP
   avulso. O revisor deve comparar decisões e recibos com observações do
   alvo, sem editar artefatos nem gerar novas mutações.
4. Separe divulgação da fonte, instalação verificada e aceite integral.
   Atualize o último relatório no controlador somente conforme OP-05.

## Ativos derivados

Registre no brief da release a revisão das instruções e a fonte de cada
ativo gerado. Revise o bloco MANTIS do [perfil instalado](agents.md), a
[configuração publicada](install.md) e o [inventário](inventory.md):
links, limites e afirmações de disponibilidade não podem contradizer o
baseline. A configuração instalada é observada por versão e hash; não
copie as regras para outro arquivo normativo. Os perfis existentes de
outros motores não viram workers do fluxo gerenciado.

Versione apenas `toolkit-delivery` e `toolkit-release-proof`, depois que os
procedimentos de entrega e prova, respectivamente, tiverem sido exercitados
e revisados. Cada skill referencia este runbook e a revisão canônica. Não
instale perfis permanentes de worker, não crie `SOUL.md` concorrente e não
use memória ou preset como fonte de autorização.
