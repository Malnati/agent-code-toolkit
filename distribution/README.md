# Distribuição do agent-code-toolkit

O [Compose de distribuição](../compose.yaml) usa a imagem do
[Containerfile](Containerfile). Destina-se a hosts Linux com Podman ou
Docker e uma pasta dedicada aos projetos. A imagem leva Ubuntu 24.04,
Python 3.12 e 3.13, Node, npm, uv, Codex CLI, MANTIS, analisadores,
ast-grep, Serena, BasedPyright, o scanner Python e a base Trivy.
O build confere os hashes do plano MCP, os lockfiles e o inventário.
O processo do toolkit usa UID e GID 1000, sem privilégios adicionais.

## Instalação a partir dos fontes

Na raiz de uma cópia confiável do projeto, indique um diretório existente
e acessível à conta do serviço. A montagem permite escrita. Exclua pastas
com credenciais e outros dados alheios ao trabalho.

```sh
export TOOLKIT_WORKSPACE=/srv/workspaces
sh distribution/install.sh --build
```

O instalador prefere Podman. Para selecionar Docker, exporte
`TOOLKIT_ENGINE=docker`. Ele usa o provedor Compose do motor e o projeto
`agent-code-toolkit`. Com Podman rootless, usa o mapeamento `keep-id` para
UID e GID 1000. Em hosts com SELinux, permita o acesso do serviço somente
à pasta dedicada. Com Docker rootless confira o mapeamento de UID antes
de montar checkouts privados.

O build precisa de internet. O instalador usa a etapa de usuário do
deployment `codex-vps` depois de instalar os pacotes do Ubuntu na imagem.
O perfil está em `/home/dev/.codex`. O diretório do toolkit é
`/home/dev/.local/agent-code-toolkit`. Mudanças nas versões ou destinos
dos MCPs exigem revisão dos planos em `provision.sh`. A CA temporária do
Cloud e os lançadores de proxy ficam restritos ao build.

## Instalação com imagem pronta

Para preparar um destino sem acesso aos servidores de pacotes, execute o
build em outro host da mesma arquitetura. Exporte e confira a imagem.

```sh
docker save -o toolkit.tar localhost/agent-code-toolkit:local
sha256sum toolkit.tar > toolkit.tar.sha256
```

Transfira a imagem por uma rota confiável e confira o hash por um canal
independente. Leve também `compose.yaml` e `distribution/install.sh`,
preservando os caminhos relativos.

```sh
sha256sum -c toolkit.tar.sha256
podman load -i toolkit.tar
export TOOLKIT_WORKSPACE=/srv/workspaces
sh distribution/install.sh --prebuilt
```

Com Docker use `docker load`. Para uma imagem local com outra tag, configure
`TOOLKIT_IMAGE`. O modo `--prebuilt` exige a imagem local. Na falta de um
provedor Compose, o instalador usa diretamente o motor com os mesmos limites
de privilégios e o nome `agent-code-toolkit`. Essa alternativa recusa a
substituição de uma instância existente.

## Operação

```sh
docker compose -p agent-code-toolkit exec toolkit toolkit-doctor
docker compose -p agent-code-toolkit exec toolkit codex
docker compose -p agent-code-toolkit down
```

Para Podman use `podman compose`. Sem provedor, use
`podman exec -it agent-code-toolkit toolkit-doctor` ou o equivalente com
Docker. A autenticação da CLI é própria do operador e do container. A
imagem não contém login. Recriar o serviço descarta o estado interno.
O código fica na pasta montada. Nunca monte o socket do motor ou todo o
diretório pessoal. Para atualizar o toolkit ou a base de vulnerabilidades,
repita a instalação com os fontes revisados ou uma imagem atualizada.
O argumento `DATABASE_DAY` usado pelo instalador renova o cache da base
por dia UTC. Confira a validade antes de uma auditoria offline.

As ferramentas locais funcionam sem acesso à rede depois da instalação.
Consultas ao modelo, repositórios remotos e dependências próprias dos
projetos podem exigir rede e autenticação. Os gates privados de release
continuam exigindo perfis, imagens e dados aprovados separadamente.
