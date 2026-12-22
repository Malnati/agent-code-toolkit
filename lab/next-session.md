# Continuação do laboratório de integração do agent-code-toolkit no Codex Cloud

## 1. Contexto

Estamos desenvolvendo um laboratório de integração baseado em Docker
Compose dentro do Codex Cloud para validar alterações no repositório
Malnati/agent-code-toolkit, simulando o ambiente real de uma VPS
Ubuntu onde um usuário comum executa o Codex.

A implementação inicial já foi realizada, testada, commitada e
publicada no GitHub.

Repositório:
https://github.com/Malnati/agent-code-toolkit

A implementação inicial foi publicada na PR #39, na branch
`feat/cloud-compose-lab`. O commit original `b680ff5` é uma referência
histórica. Após squash merge, use a versão integrada na main como base.
Não faça merge na main nesta nova sessão sem solicitação explícita.

## 2. Validação inicial do ambiente Cloud

Antes de realizar qualquer alteração, inspecione o ambiente atual.

### 2.1. Validação do secret REPO_ACT_PAT

Acabei de configurar uma variável denominada REPO_ACT_PAT contendo
um Personal Access Token do GitHub destinado ao repositório
Malnati/agent-code-toolkit.

Verifique:

- Se a variável está definida.
- Se possui conteúdo não vazio.
- Se está disponível durante a inicialização do ambiente.
- Se está disponível durante a execução normal das tarefas.
- Se foi configurada como secret ou variável de ambiente.
- Se a configuração publicada do ambiente corresponde à instância
  atual do Cloud.

Caso esteja disponível, valide sua autenticação diretamente no
GitHub utilizando operações somente leitura.

Verifique as permissões efetivas para:

- Consultar o repositório.
- Consultar branches.
- Consultar commits.
- Ler conteúdos.
- Publicar alterações, verificando as permissões declaradas sem
  executar um push de teste.
- Gerenciar pull requests, quando identificável.

Diferencie a autenticação pelo REPO_ACT_PAT da autenticação nativa
fornecida pelo GitHub integrado ao Codex Cloud.

Não utilize credenciais alternativas silenciosamente durante a
validação específica do PAT.

Nunca:

- Exiba o valor do token, mesmo parcialmente.
- Registre o token em logs.
- Grave o token em arquivos versionados.
- Inclua o token em URLs Git.
- Inclua o token no Dockerfile ou nas camadas da imagem.
- Utilize o PAT como credencial da OpenAI.
- Encaminhe o PAT ao container sem necessidade comprovada.

Caso a variável esteja indisponível, investigue a configuração do
ambiente e explique a causa identificada.

Apresente o resultado dessa validação separadamente e continue as
demais atividades que não dependam do PAT.

### 2.2. Validação das dependências

Verifique a disponibilidade e as versões de:

- Docker Engine.
- Docker Compose.
- Docker BuildKit.
- Docker rootless.
- Git.
- GitHub CLI.
- GNU Make.
- Python.
- uv.
- Node.js.
- npm.
- jq.
- curl.
- Codex CLI.
- ShellCheck.
- bubblewrap.

Verifique também:

- Política de acesso à rede.
- Proxy HTTP e HTTPS.
- Certificados de confiança do ambiente.
- Mapeamento de UID e GID.
- Disponibilidade de namespaces de usuário.
- Espaço em disco.
- Disponibilidade dos checkouts.

Não reinstale ferramentas que já estejam disponíveis e compatíveis.

## 3. Recuperação da implementação existente

Localize o checkout do agent-code-toolkit.

Inspecione o estado Git antes de realizar checkout.

Consulte a PR #39. Se já estiver integrada, atualize as referências do
origin e crie uma branch de desenvolvimento a partir da main remota atual.
Se ainda estiver aberta, continue na branch feat/cloud-compose-lab.
Preserve alterações locais e confira a presença dos arquivos do laboratório.

Não faça reset destrutivo, force push, merge ou rebase automático.

Leia integralmente:

- AGENTS.md
- README.md
- lab/README.md
- Makefile
- lab/compose.yaml
- lab/default.yaml
- lab/Dockerfile
- lab/toolkit/Dockerfile
- lab/probe.py
- lab/test_probe.py
- lab/smoke.md
- docs/install.md
- docs/architecture.md

Inspecione também os componentes relevantes do instalador,
manifestos, políticas MANTIS, hooks e MCPs.

Siga as instruções do AGENTS.md, incluindo TDD, análise de segurança,
verificação de dependências e atualização do inventário.

## 4. Arquitetura obrigatória

Preserve os seguintes requisitos:

- Docker Engine rootless.
- Docker Compose.
- Ubuntu 24.04.
- Usuário comum dev, UID/GID 1000.
- Codex executado como usuário não root.
- Ausência de privileged.
- cap_drop ALL.
- no-new-privileges.
- Nenhuma montagem do socket Docker do host.
- Codex CLI conforme manifest/sources.lock.
- Deployment oficial codex-vps.
- CODEX_HOME=/home/dev/.codex.
- Workspace interno em /srv/workspaces.

O instalador pode utilizar privilégios administrativos durante a
construção da imagem, conforme o procedimento oficial.

Todas as execuções normais do Codex e dos prompts devem acontecer
como usuário dev, sem privilégios administrativos.

O objetivo é reproduzir fielmente o comportamento operacional da
VPS Ubuntu utilizada em produção.

## 5. Montagem dos repositórios

Utilize diretamente os checkouts existentes no Codex Cloud,
com bind mounts de leitura e escrita.

Repositórios obrigatórios:

- Malnati/agent-code-toolkit
- Aneety/framey
- Aneety/framey-agents
- Aneety/framey-backend
- Aneety/framey-devops
- Aneety/framey-qa
- Aneety/framey-sspa
- Aneety/framey-website

Estrutura interna esperada:

```text
/srv/workspaces/
├── agent-code-toolkit/
├── framey/
├── framey-agents/
├── framey-backend/
├── framey-devops/
├── framey-qa/
├── framey-sspa/
└── framey-website/
```

Não crie clones duplicados.

Não altere recursivamente as permissões ou os proprietários dos
checkouts para contornar problemas de acesso.

Não monte o diretório pessoal completo do usuário do Cloud.

Considere que alterações, commits e checkouts realizados dentro do
container afetam diretamente os repositórios externos.

Preserve alterações humanas e não modifique os projetos Framey
durante testes sem necessidade explícita.

## 6. Descobertas técnicas da sessão anterior

### 6.1. Docker rootless e sandbox

Na sessão anterior foram utilizadas as seguintes versões:

- Docker Engine 29.9.2.
- Docker Compose 2.40.3.
- Ubuntu 24.04.
- Codex CLI 0.174.0 instalado no laboratório.

O Docker rootless permitiu o mapeamento direto do UID 1000 do host
para o UID 1000 do container.

O perfil seccomp padrão bloqueou a criação dos namespaces necessários
ao bubblewrap e ao sandbox do Codex.

Foi validado um perfil derivado do seccomp do Moby com as seguintes
syscalls adicionais:

- clone
- unshare
- mount
- umount2
- pivot_root

O bubblewrap funcionou reutilizando o /proc existente no container.
A montagem de uma nova instância de procfs falhou.

Preserve essas proteções e investigue melhorias que reduzam as
permissões adicionais sem comprometer o funcionamento do sandbox.

Não utilize seccomp=unconfined como solução permanente.

### 6.2. Rede e proxy

O ambiente anterior utilizava um proxy HTTPS e uma CA própria.

O endereço do proxy precisava ser resolvido pelo host para funcionar
corretamente dentro do container.

O instalador oficial sanitiza variáveis de ambiente durante algumas
etapas de instalação.

Foi necessário adaptar temporariamente a cópia de build dos arquivos:

- install/lib/codex-vps.sh
- install/mcp_dependencies.py

O inventário dessa cópia foi regenerado durante o build.

Avalie uma solução mais sustentável para essa necessidade,
preferencialmente eliminando as substituições por sed realizadas
no Dockerfile e preservando o comportamento padrão de produção.

Não desabilite:

- Verificação TLS.
- Validação de certificados.
- Verificação de hashes.
- Verificação do inventário.
- Controles de segurança existentes.

## 7. Revalidação da implementação

A sessão anterior concluiu com sucesso:

- Docker rootless funcional.
- Ubuntu 24.04 funcional.
- Usuário dev sem capabilities.
- Codex CLI funcional.
- Bubblewrap PASS.
- Sandbox do Codex PASS.
- Bloqueio de escrita fora do workspace PASS.
- Bind mounts PASS.
- Oito repositórios acessíveis.
- Instalação do toolkit concluída.
- Integridade de 140 arquivos instalados verificada.
- Hooks MANTIS ativos.
- MCP ast-grep pronto.
- MCP Serena pronto.
- Dez grupos de testes existentes aprovados.
- ShellCheck aprovado.
- Segurança Python sem achados HIGH ou CRITICAL.

Reproduza essas verificações na nova sessão.

Utilize os comandos disponíveis no Makefile:

```text
make lab-setup
make lab-build
make lab-unit
make lab-test
make lab-up
make lab-check
make lab-integration
make lab-plan
make lab-install APPROVE_DEPS=<SHA256_DO_PLANO>
make lab-up LAB_IMAGE=installed
make lab-doctor
make lab-diff
```

Inspecione o plano de dependências antes da instalação.
Obtenha o SHA-256 do plano gerado na sessão atual e respeite as
regras de aprovação do projeto.

Não reutilize automaticamente hashes de sessões anteriores.

O comando make lab-default é uma prova de controle negativo.
Sua falha pode ser esperada devido ao seccomp padrão.

Diferencie falhas esperadas de regressões reais.

## 8. Autenticação do Codex interno

Este é um impedimento ainda não resolvido.

Na sessão anterior:

- O Codex CLI externo informou "Logged in using ChatGPT".
- Uma tentativa de reutilização da sessão foi reconhecida localmente
  pelo Codex interno.
- Uma chamada real ao modelo retornou HTTP 401 Unauthorized.
- Uma chamada equivalente pelo próprio CLI externo também retornou
  HTTP 401 Unauthorized.

Portanto, o resultado de codex login status isoladamente não comprova
que o serviço aceita solicitações ao modelo.

Investigue se existe atualmente algum mecanismo oficialmente
suportado para reutilizar a autenticação gerenciada pelo Codex Cloud
em uma instância do Codex CLI executada dentro do container.

Consulte preferencialmente a documentação oficial da OpenAI e os
recursos disponibilizados pelo próprio ambiente.

Restrições obrigatórias:

- Não utilizar OPENAI_API_KEY.
- Não utilizar API key independente.
- Não realizar login adicional pelo ChatGPT.
- Não iniciar autenticação por código de dispositivo.
- Não copiar, extrair ou encaminhar tokens internos da plataforma.
- Não modificar a autenticação original do Codex Cloud.
- Não utilizar REPO_ACT_PAT para autenticar serviços OpenAI.
- Não contornar mecanismos de autenticação ou isolamento.

Caso exista uma solução oficialmente suportada, implemente-a e
valide uma chamada real ao modelo como usuário dev.

Utilize:

```sh
make lab-verify-chatgpt
```

Esse comando verifica uma resposta real do modelo através de um
problema matemático aleatório.

Caso a reutilização da autenticação permaneça indisponível, documente
a limitação e prossiga com a arquitetura de controle externo descrita
na próxima seção.

A indisponibilidade de autenticação do Codex interno não deve
interromper o restante da implementação.

## 9. Próximas fases da implementação

### Fase 2 — Inicialização reproduzível do Cloud

Implemente ou aprimore a preparação automática das dependências
necessárias ao laboratório.

Avalie a criação de:

scripts/setup-codex-cloud.sh

Ou o reaproveitamento do make lab-setup como ponto de entrada oficial.

A inicialização deverá ser:

- Idempotente.
- Reproduzível.
- Compatível com novas sessões do Cloud.
- Capaz de diagnosticar dependências ausentes.
- Capaz de detectar configurações incompatíveis.
- Segura em relação aos secrets.
- Compatível com o proxy e certificados do ambiente.
- Capaz de aproveitar caches existentes.

Documente exatamente o que deve ser configurado nos scripts de
inicialização e manutenção do ambiente Codex Cloud.

### Fase 3 — Substituições dinâmicas

Implemente uma estrutura declarativa para substituição de arquivos
e variáveis durante a inicialização do laboratório.

Permita configurar, quando aplicável:

- config.toml
- AGENTS.md
- hooks.json
- Configurações MCP.
- Políticas MANTIS.
- Arquivos de configuração dos cenários.
- Modelo do Codex.
- Perfis de execução.
- Versão do toolkit.
- Modo de instalação.
- Cenário de validação.

Avalie um manifesto de overrides com configurações versionadas
de exemplo e configurações locais ignoradas pelo Git.

Implemente proteção contra:

- Path traversal.
- Symlinks maliciosos.
- Destinos fora das áreas permitidas.
- Sobrescrita acidental de arquivos do host.
- Vazamento de secrets.
- Configurações inválidas.

Permita restaurar a configuração original do laboratório.

### Fase 4 — Controle externo pelo Codex Cloud

Implemente uma interface para que o Codex Cloud externo possa
controlar o laboratório e executar validações diretamente no
container Ubuntu como usuário dev.

O objetivo é permitir que o modelo já autenticado nesta sessão
realize o raciocínio e utilize o container como ambiente de execução.

Avalie comandos como:

```sh
make lab-exec
make lab-status
make lab-logs
make lab-validate
make lab-report
```

Permita selecionar o repositório de trabalho dentro do container,
executar comandos autorizados, recuperar stdout, stderr e exit code
e consolidar resultados.

Preserve os controles de segurança e documente quais verificações
dependem de uma sessão real do Codex interno.

Não considere uma execução direta via docker compose exec como
prova suficiente de que os hooks do Codex foram acionados.

### Fase 5 — Cenários automatizados de integração

Implemente uma suíte de integração separada dos testes unitários.

Contemple os seguintes cenários:

1. Instalação limpa do toolkit.
2. Upgrade de versão anterior.
3. Reinstalação idempotente.
4. Verificação de integridade.
5. Validação dos oito workspaces.
6. Inicialização e prontidão do ast-grep.
7. Inicialização e prontidão do Serena.
8. Segurança Python offline.
9. Políticas MANTIS.
10. Hooks PreToolUse, PostToolUse e Stop.
11. Operações Git locais.
12. Substituições dinâmicas.
13. Persistência das configurações.
14. Falhas controladas por dependências ausentes.
15. Ausência de credenciais.
16. Validação do sandbox.
17. Validação de permissões do usuário dev.
18. Verificação de isolamento entre host e container.

Utilize fixtures e diretórios temporários para testes que possam
alterar ou destruir arquivos.

Não execute alterações destrutivas nos checkouts reais do Framey.

### Fase 6 — Desenvolvimento iterativo do toolkit

Permita testar alterações locais ainda não commitadas do
agent-code-toolkit dentro do laboratório.

O fluxo desejado é:

1. Alterar o código no checkout externo.
2. Disponibilizar a alteração no ambiente interno.
3. Atualizar a instalação do toolkit.
4. Executar toolkit-doctor.
5. Executar os cenários selecionados.
6. Coletar os resultados.
7. Corrigir eventuais falhas.
8. Repetir o processo.

Evite reconstruções completas desnecessárias da imagem.

Diferencie explicitamente o código-fonte montado da versão
efetivamente instalada no prefixo do usuário dev.

### Fase 7 — Relatórios e diagnóstico

Implemente relatórios estruturados em Markdown e JSON.

Inclua, quando disponível:

- Data e hora.
- Versões das ferramentas.
- SHA dos repositórios.
- Versão instalada do toolkit.
- Identificação do cenário.
- Resultado PASS, FAIL, SKIP ou BLOCKED.
- Código de saída.
- Duração.
- Diagnóstico sanitizado.
- Próximo passo recomendado.

Não registre credenciais, tokens, dados de autenticação ou conteúdos
sensíveis dos projetos.

Mantenha relatórios e artefatos temporários fora do controle de
versão.

## 10. Qualidade e segurança

Siga as convenções do projeto e execute as verificações aplicáveis:

- TDD vermelho → verde.
- Testes unitários com fixtures e mocks.
- Testes de integração isolados.
- Análises de segurança Python.
- ShellCheck.
- Validação do Docker Compose.
- Verificação dos Dockerfiles.
- Testes de regressão.
- Atualização da documentação.
- Atualização do inventário.
- Verificação de reproducibilidade.

Execute, conforme aplicável:

```sh
python3 scripts/build-inventory.py
sh tests/run.sh
sh .github/scripts/lint-shell.sh
sh install/verify.sh
make lab-test
make lab-integration
make lab-doctor
```

Não enfraqueça controles de segurança para obter resultados positivos.

## 11. Controle de versão

Para qualquer alteração versionável, faça commit seletivo, push e abra
uma PR para main ou atualize a PR existente da branch, sem solicitar
aprovação prévia. Registre as verificações conforme o AGENTS.md.

Não realize:

- Merge na main.
- Force push.
- Rebase destrutivo.
- Alterações em branches não relacionadas.
- Publicação de imagens Docker.
- Deploy na VPS.
- Push nos projetos Framey.

Ao final, apresente as alterações realizadas, os testes executados,
os resultados e os impedimentos remanescentes.

## 12. Ordem de execução

Comece pelas seguintes atividades:

1. Validar a disponibilidade e o funcionamento do REPO_ACT_PAT.
2. Conferir a configuração publicada do ambiente Cloud.
3. Consultar a PR #39 e preparar a branch conforme a seção 3.
4. Confirmar a presença da implementação do laboratório.
5. Inspecionar a implementação existente.
6. Reproduzir os testes da sessão anterior.
7. Investigar a autenticação suportada do Codex.
8. Prosseguir com as próximas fases de implementação.

Apresente um diagnóstico inicial conciso antes de iniciar as
alterações.

Depois, prossiga autonomamente com a implementação, validação e
documentação, comunicando descobertas importantes durante o trabalho.

Não interrompa o desenvolvimento por impedimentos que afetem apenas
uma funcionalidade quando houver outras atividades independentes
que possam ser concluídas.
