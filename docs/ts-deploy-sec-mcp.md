# Gate offline de releases TypeScript

O aceite de uma release TypeScript por este gate não comprova a origem do
Orca instalado no host pareado; consulte o
[registro de proveniência W1](w1-orca-intake.md).

O pacote [ts-deploy-sec-mcp](../packages/ts-deploy-sec-mcp/) expõe seis tools
por stdio. Cada tool tem um esquema fechado, sem argumentos livres. A release
e o escopo vêm de `/policy/release.json`, produzido pelo pipeline confiável,
não pelo código candidato ou pelo agente. Nem o agregador recebe relatórios de
fora: ele executa as cinco verificações na mesma sessão. Isso impede que um
cliente escolha um subdiretório vazio ou omita um controle obrigatório.

| Tool | Motor | Bloqueio |
| --- | --- | --- |
| `verify_ts_types_and_lint` | tsc, Oxlint + oxlint-tsgolint, ESLint Security + React | Diagnóstico, ausência de cobertura reportada ou erro |
| `scan_ts_sast_taint` | Opengrep intra-arquivo, regras locais | Achado, erro ou nenhum alvo analisado |
| `scan_release_secrets` | Gitleaks `dir` e, se exigido, `git` | Achado, histórico obrigatório ausente ou scan incompleto |
| `audit_ts_supply_chain` | OSV-Scanner, license-checker-rseidelsohn, CycloneDX npm | Qualquer advisory OSV, licença fora da lista, inventário faltante ou falha no SBOM exigido |
| `verify_deploy_iac_and_image` | Checkov, Trivy, Dockle | IaC reprovada/suprimida, CVE HIGH/CRITICAL ou sem classificação, alerta WARN/FATAL ou erro |
| `evaluate_deployment_gate` | Agregador interno | Qualquer verificação sem aprovação ou erro ao gravar os artefatos |

### Insumos de execução

O operador precisa preparar quatro árvores separadas:

- **Release:** snapshot imutável, sem `.git` do checkout candidato. Preencha
  `subpath` com a raiz do pacote e `tsconfig_path`/`lockfile_path` relativos a
  ela. `iac_path` e `image_tar_path` são relativos à raiz da release. A árvore
  de dependências já deve estar materializada offline, sem links para fora do
  snapshot. O inventário compara identidades nome/versão do OSV com a árvore
  instalada; não constitui prova de integridade de cada arquivo instalado.
- **Política:** use o [plano de exemplo](../packages/ts-deploy-sec-mcp/release.example.json),
  substitua os marcadores de digest, forneça `opengrep/` com regras YAML locais
  revisadas e, se necessário, `git-history/` com um espelho Git **bare** completo,
  sem alternates, config do candidato, hooks, includes ou filtros. Relacione o
  espelho ao commit escaneado no estágio confiável. A cobertura de SAST depende
  das fontes, sinks e linguagens contemplados nessas regras; não é prova de
  ausência de vulnerabilidades. Revise exclusões e configurações TypeScript:
  o compilador e Oxlint podem resolver projetos TypeScript de maneira distinta.
- **Espelhos:** `osv/osv-scalibr/npm/all.zip`, `trivy/db/{trivy.db,metadata.json}`
  e `freshness.json` com timestamps UTC `osv` e `trivy`, formato
  `YYYY-MM-DDTHH:MM:SSZ`. Datas futuras, vencidas (>7 dias) ou ausentes não
  aprovam. O produtor confiável verifica procedência e integridade dos
  espelhos antes de disponibilizá-los. O scanner não baixa nada.
- **Artefatos:** diretório privado, descartável por estágio, com quota e acesso
  restrito ao operador. O processo não pode criar ou modificar mounts de entrada.
  Não reutilize o diretório do agente como evidência de promoção.

A análise de licenças exige inventário não vazio e identificável. O SBOM
`cyclonedx-npm` é suportado para `package-lock.json`; se exigido com pnpm,
a verificação bloqueia, em vez de produzir um inventário potencialmente
enganoso. Não converta o lockfile no estágio de promoção.

### Construção e qualificação

Prepare, fora da zona offline, uma base Node 22.18+ aprovada por digest (com
npm, Git e bibliotecas compatíveis). Pré-carregue a base no Podman. Monte um contexto de build descartável, fora do checkout, com o conteúdo de
`packages/ts-deploy-sec-mcp/`. No subdiretório `vendor/` desse contexto, forneça:

1. `npm-cache.tar` com o cache de npm necessário para o `package-lock.json`
   do servidor; o build roda `npm ci --offline --ignore-scripts`.
2. `tools.tar` com a distribuição **Linux** da pilha, preparada para a arquitetura
   da base. O arquivo deve ter `bin/` na raiz, com os executáveis nos nomes
   verificados pelo Containerfile. Inclua Node packages e dependências
   fixados para tsc, Oxlint, oxlint-tsgolint, ESLint,
   `@typescript-eslint/parser`, `eslint-plugin-security`,
   `eslint-plugin-react`, `@cyclonedx/cyclonedx-npm` e
   `license-checker-rseidelsohn`. Os módulos ESLint devem ser
   resolvíveis de `/opt/tools/eslint.security.config.mjs`. Empacote Opengrep,
   Gitleaks, OSV-Scanner v2, Trivy, Dockle e Checkov com suas dependências.
   Não coloque credenciais no bundle.
3. Obtenha os dois hashes SHA-256 de um manifesto externo aprovado. Não trate
   um hash gerado junto com um pacote não verificado como prova de origem.

```sh
cd "${TS_SEC_BUILD_CONTEXT:?}"
podman info >/dev/null &&
  podman build --pull=never --network=none \
    --build-arg "BASE_IMAGE=${APPROVED_BASE_DIGEST:?}" \
    --build-arg "NPM_CACHE_SHA256=${APPROVED_NPM_CACHE_SHA256:?}" \
    --build-arg "TOOLS_SHA256=${APPROVED_TOOLS_SHA256:?}" \
    -f Containerfile.ts-sec-mcp -t ts-deploy-sec-mcp:qualification .
```

**Não habilite promoção sem qualificar os motores reais.** Execute um caso
limpo e dois negativos por motor (achado e falha de execução/cobertura);
verifique também base vencida, timeout, saída malformada, tentativa de escrita
nos mounts de entrada e ausência de rota de rede. Fixe no manifesto externo
as versões verificadas, incluindo formatos/flags do Opengrep e OSV-Scanner.
O teste de protocolo usa o [SDK MCP](https://github.com/modelcontextprotocol/typescript-sdk/blob/1.32.2/docs/server.md);
o cache OSV segue a [estrutura do scanner](https://google.github.io/osv-scanner/offline-mode/).
Após qualificação, publique e pré-carregue a imagem via registro privado no
estágio confiável. A etapa de análise não faz pull nem push.

### MCP e CI

Use [mcp_servers.example.json](../packages/ts-deploy-sec-mcp/mcp_servers.example.json).
O pipeline define `TS_SEC_IMAGE` (referência OCI por digest), `RELEASE_DIR`,
`TS_SEC_POLICY`, `OFFLINE_VULN_DBS` e `PIPELINE_ARTIFACTS` fora do controle do
cliente MCP. Use Podman rootless e mantenha o launcher, o manifesto e a etapa CI
em configuração protegida, fora do checkout candidato.

A triagem via MCP recebe contagens e estados, sem stdout/stderr dos motores,
trechos do código ou valores detectados. O SARIF 2.1.0 mantém todos os
achados normalizados sem anexar texto bruto; o agregador interno produz
SARIF consolidado e HTML com contagens. Caminhos e identificadores no SARIF
e metadados no SBOM continuam dados não confiáveis: não os execute, não os
publique automaticamente e não os injete no contexto de agentes. Saídas
acima do limite ou erros não são convertidos em sucesso.

No estágio confiável de promoção, rode novamente com artefatos privados e
não montados no agente. O executor deve fornecer o digest esperado da
mesma release que promove e manter os snapshots estáveis até a publicação.
A referência à imagem candidata é verificada também pelo SHA-256 do tar
antes da análise. O JSON do agente nunca autoriza deploy.

```sh
set -eu
receipt="$(run-isolated --ci)"
printf '%s\n' "$receipt" |
  jq -e --arg expected "${EXPECTED_RELEASE_DIGEST:?}" \
    '.gate_passed == true and .release_digest == $expected' >/dev/null
```

Testes locais: `npm ci --ignore-scripts && npm run typecheck && npm test`
na pasta do pacote. Os testes incluem protocolo stdio, respostas simuladas e
launcher com Podman simulado. Não confundem fixtures com auditoria real.
