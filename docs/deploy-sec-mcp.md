# Verificação offline de releases via MCP

Os controles de release abaixo não provam qual build do Orca está instalado
no host pareado; essa evidência pertence ao
[registro de proveniência W1](w1-orca-intake.md).

O pacote [deploy-sec-mcp](../packages/deploy-sec-mcp/) expõe seis ferramentas por
**stdio**. Não há servidor de terminal, serviço HTTP, execução de comandos
fornecidos pelo cliente, recursos MCP, acesso ao registro ou socket do Podman
dentro do contêiner. Consulte o [manifesto de privilégios](../packages/deploy-sec-mcp/privileges.json)
e o [lançador que aplica o isolamento](../packages/deploy-sec-mcp/run-isolated).
A [proposta inicial](Prompt-seguranca-estatica-offline-python-via-mcp.md) é
referência histórica; não use o código de exemplo dela em produção.

| Ferramenta | Executa | Critério de bloqueio |
| --- | --- | --- |
| `lint_container_definitions` | Hadolint e Conftest (Dockerfile/YAML/INI) | Achados do Hadolint, falhas/avisos de política ou ausência de avaliação |
| `validate_podman_quadlets` | Conftest INI, gerador Podman em dry-run e geração real em diretório temporário, `systemd-analyze verify` | Unidade rejeitada, saída ausente ou diagnóstico da geração/verificação |
| `scan_release_secrets` | Betterleaks 1.9.0 em arquivos e, quando exigido, histórico Git confiável | Achado ou scan incompleto |
| `audit_candidate_image` | Trivy, Dockle, Syft (CycloneDX) e Grype | CVE HIGH/CRITICAL, Dockle WARN/FATAL, SBOM ou base inválida |
| `verify_iac_and_scripts` | Opengrep com regras locais e Checkov para Terraform/Kubernetes | Achados, supressões Checkov, erros de análise ou ausência de cobertura |
| `evaluate_deployment_gate` | Agregação determinística dos recibos | Falha, erro, recibo ausente, repetido, de outra sessão ou release |

Os cinco scanners recebem **zero argumentos do agente**: escopo, políticas e
modo de histórico vêm de um plano aprovado pelo pipeline. O agregador recebe
apenas `release_id` e até cinco IDs de recibos em `reports`; não aceita relatórios
nem vereditos do cliente. Não inclua uma referência a tag, nível de severidade,
opções de CLI ou caminho de política no pedido do agente.

## Construção e cadeia de suprimentos

No ambiente de preparação, fora do scanner:

1. Pré-carregue no Podman uma imagem Linux **aprovada por digest**, com Python
   3.12+ e `venv`/`ensurepip`, Git, Podman, seu gerador
   `/usr/lib/systemd/system-generators/podman-system-generator`,
   `/usr/bin/systemd-analyze` e as unidades/dependências do ambiente alvo.
   Use a mesma família/versão de Podman e systemd da implantação.
2. Em `packages/deploy-sec-mcp/vendor/`, materialize, a partir de fontes
   verificadas e de pins revisados para sua plataforma:
   - `tools/`: executáveis Linux Hadolint, Conftest, Betterleaks **v1.9.0**,
     Trivy, Dockle, Syft, Grype e distribuição autocontida do Opengrep;
     nomes em minúsculas, como em `verify_bundle.py`.
   - `wheels/` e `requirements.lock`: SDK oficial `mcp` série 1.x (teste
     de protocolo com **1.26.0**) e Checkov, com dependências transitivas
     fixadas por versão/hash e wheels compatíveis com a base. Não use URLs no lock.
   - `SHA256SUMS`: manifesto **aprovado externamente**, com duas separações
     por espaço entre o hash e o caminho relativo de cada arquivo acima.
     O build confere cobertura e hashes; um manifesto criado junto com
     binários não verificados não prova procedência.
3. Compile sem rede e sem resolver imagens por tag:

   ```sh
   cd packages/deploy-sec-mcp
   podman info >/dev/null &&
     podman build --network=none --pull=never \
       --build-arg "BASE_IMAGE=${APPROVED_BASE_DIGEST:?}" \
       -f Containerfile.mcp-sec -t deploy-sec-mcp:qualification .
   ```

4. Qualifique **os binários reais no contêiner**, com um caso limpo, dois casos
   bloqueados por scanner, base faltante/vencida e configuração inválida.
   Verifique que o contêiner não possui rede, não grava nos três mounts de
   entrada e não inicia unidades systemd. Depois publique a imagem em registro
   privado e configure o digest verificável. O registro e a etapa de preparação
   não fazem parte da fronteira offline. Nenhum binário ou digest de exemplo
   neste repositório constitui bundle qualificado.

Fontes de compatibilidade: [SDK MCP](https://github.com/modelcontextprotocol/python-sdk),
[Conftest](https://github.com/open-policy-agent/conftest/blob/master/parser/parser.go),
[Quadlet](https://docs.podman.io/en/stable/markdown/podman-systemd.unit.5.html),
[Trivy offline](https://trivy.dev/docs/v0.56/advanced/air-gap/),
[Betterleaks v1.9.0](https://github.com/betterleaks/betterleaks/tree/v1.9.0),
[Dockle](https://github.com/goodwithtech/dockle#common-examples),
[Grype offline](https://oss.anchore.com/docs/guides/vulnerability/database/),
[Checkov](https://www.checkov.io/2.Basics/CLI%20Command%20Reference.html).

## Entradas controladas pelo pipeline

- **Release**: exportação imutável, fora do checkout de desenvolvimento, sem
  `.git`, links simbólicos ou hard links, arquivos especiais ou configurações
  de supressão dos scanners. Mantenha a origem sem escritores por toda a
  verificação; bind mounts somente leitura não impedem que o host a altere.
  Exporte uma imagem por plataforma, em arquivo Docker não comprimido
  (`podman save --format docker-archive -o release.tar <imagem-local>`).
  A direção de publicação deve promover exatamente o conteúdo verificado;
  preserve também a associação entre o SHA-256 do tar, o digest publicado e
  a identidade da release. Não é aceito acesso ao armazenamento local de imagens.
- **Política**: quatro diretórios de montagem independentes, preparados pelo
  pipeline, não pelo agente. Em `INTERNAL_POLICIES`, copie o
  [plano de exemplo](../packages/deploy-sec-mcp/release.example.json) para
  `release.json`; preencha o hash do tar, enumere todas as definições e a
  pasta Quadlet do release. O MVP aceita layout plano, sem drop-ins, com
  `.container`, `.pod`, `.network` e `.volume`. Inclua
  `rego/docker/`, `rego/yaml/`, `rego/ini/` com regras locais no namespace
  `main`, `opengrep/` com as regras locais, e `checkov.yaml` e `grype.yaml`
  aprovados (`{}` quando não há configuração especial). Forneça
  `.trivyignore` revisado (vazio sem exceções); o arquivo da release não é usado.
  Uma exceção Trivy não dispensa o Grype: revise independentemente suas regras
  de exceção, com escopo e prazo fora do agente. Se `scan_git_history=true`,
  disponibilize `trusted-history.git/`, um repositório bare criado pelo
  pipeline, sem configuração/hooks/objetos alternativos originados do candidato.
  O gate não obtém históricos via rede.
- **Bases**: `OFFLINE_DATABASES/trivy/{db,java-db}/` (Trivy DB v2 e Java DB
  compatíveis) e `OFFLINE_DATABASES/grype/` (cache importado com metadados).
  Trivy exige as duas bases com no máximo 72 horas; Grype valida a idade segundo
  a configuração qualificada. O pipeline verifica integridade e procedência
  dos espelhos antes de disponibilizá-los. Não desative a validação de idade.
- **Auditoria**: use diretório **vazio, privado e com quota** por execução,
  gravável pelo usuário que invoca Podman rootless. Os JSONs e o SBOM ficam
  nele, nunca no retorno MCP. São dados não confiáveis: podem conter código,
  instruções embutidas e credenciais. Não anexe automaticamente a PRs nem
  injete no contexto do agente. O relatório Betterleaks persistido contém
  só a contagem; não persista o relatório bruto nem o stderr desse motor.

## Execução e promoção

Use o [exemplo de cliente MCP](../packages/deploy-sec-mcp/mcp_servers.example.json)
com valores literais definidos pelo pipeline. Pré-carregue o digest localmente:
o lançador usa `--pull=never`. Os mounts usam `:Z`; disponibilize diretórios
dedicados, não áreas de uso compartilhado. Não herde mounts globais do Podman,
credenciais, proxies ou sockets do host. Os cinco relatórios cabem no contexto
porque o servidor devolve apenas estados, contagens e nomes de artefatos fixos.
Há limites de memória, CPU, processos, arquivos, tempo por motor e espaço
temporário. Configure também um timeout global no job; timeout, ausência de
recibo, saída malformada e saída acima do limite não aprovam.

Para produção, use um job obrigatório **fora do controle do agente**. Rode
`run-isolated gate` com os mesmos pins e entradas, mas outro diretório de
auditoria vazio. Exija código 0 e `gate.json` para o ID e hash esperados;
não promova com base em uma fala do agente ou em um arquivo gravado por outro
job. Código 1 representa bloqueio e código 2 falha de inicialização ou
persistência. Restrinja o job de promoção ao resultado autenticado desse job
de verificação, não a um JSON enviado pelo cliente MCP.

O resultado atesta os testes executados no escopo definido; não garante ausência
de vulnerabilidades ou segredos. As regras e limitações dos motores (por
exemplo, formatos de IaC, arquivos ignorados por heurísticas e conteúdo
compactado) precisam de testes de cobertura no fluxo da organização.
