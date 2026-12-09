# Aceite do inventário e do registro MCP

Os testes deste documento validam o inventário e o registro MCP do toolkit,
não a proveniência do Orca instalado no host pareado; consulte o
[registro W1](w1-orca-intake.md).

O produto é aprovado somente se os testes unitários verificarem os efeitos e
saídas, não apenas o código de saída. Os testes usam HOME e Git descartáveis,
um executável Podman simulado e respostas controladas dos scanners. Nenhum
cliente de agente, imagem de produção ou integração externa é autorizado pelos
testes.

| Fluxo | Dois ou mais cenários de exceção | Prova local |
| --- | --- | --- |
| Listar o inventário | Comando inválido; servidor desconhecido; documentação divergente | JSON, tabela e identificação sem colisões |
| Registrar e reinstalar por checkout ou usuário | Sem confirmação; configuração inválida; arquivo versionado; entrada manual; link simbólico | Seis seleções nos dois escopos; conteúdo e data de modificação estáveis na reaplicação |
| Simular sem gravar | Destino inválido; perfil de gate ausente | Sem configuração, exclusões ou estado criados |
| Aprovar plano e adquirir antes de escrever | Hash divergente; troca de escopo; adiamento; falha de aquisição; conflito nativo | Hash canônico, operações simuladas e ordem dos efeitos |
| Usar arquivos locais ou baixar imagem por digest | Arquivo ausente; SHA-256 divergente; Podman sem rootless; falha de inspeção | Simulações distinguem cache local, pull autorizado e recusa |
| Conferir e remover somente registros próprios | Registro ausente; entrada alterada; arquivo protegido | Registro saudável; preservação de entradas não gerenciadas; remoção repetível |
| Lançar gates com perfil autorizado | Imagem sem digest; Podman não-rootless; imagem ausente | Nenhuma execução durante o registro e diagnóstico; processo substituído por fixture no lançamento |
| Avaliar resultados de MCP | Recibo inválido; argumentos incorretos; falha de preparação | Resposta estruturada preservada e mensagem com ação concreta |
| Executar o instalador legado com resumo final | Sem `--yes`; parâmetro inválido | Um relatório sem prompt; simulação sem gravação |

Nenhuma prova local de configuração equivale à aceitação de promoção.
Próximo passo: use `sh tests/run.sh` para verificar código e contratos, e
`sh install/verify.sh` para conferir o snapshot de distribuição.

O teste de distribuição copia apenas os artefatos do toolkit para um prefixo
temporário e comprova a rejeição de catálogo adulterado e de lançador TypeScript
ausente. Não baixa nem executa ferramentas externas.

No laboratório privado, mantenha o aceite HTTP pelo Kong separado do MCP
stdio. Para cada servidor, execute `initialize`, `tools/list` e ao menos uma
chamada que valide o resultado, incluindo controle negativo. Para gates,
declare motor e versão efetivamente executados; reconstrua os recibos sem
trechos nem valores brutos. Um scanner que passou não qualifica os demais.
Sem bases atuais e políticas aprovadas, o veredito da release deve bloquear.
