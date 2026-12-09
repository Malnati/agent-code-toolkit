# Verificação offline de releases Python

O aceite de uma release Python por este gate não comprova a origem do Orca
instalado no host pareado; consulte o
[registro de proveniência W1](w1-orca-intake.md).

O pacote [py-deploy-sec-mcp](../packages/py-deploy-sec-mcp/) oferece seis
ferramentas tipadas em MCP stdio e um comando independente para o gate de CI.
Não existe ferramenta de shell, comando arbitrário, servidor HTTP ou montagem
do socket do runtime.

| Ferramenta | Verificação | Política |
|---|---|---|
| `scan_python_sast` | Bandit e Opengrep intra-arquivo | Bandit HIGH; qualquer violação no catálogo Opengrep aprovado |
| `run_pysa_taint_audit` | Pyrefly e Pyre/Pysa | Ambos devem completar sem erro; qualquer regra Pysa violada bloqueia; obrigatório em produção |
| `audit_python_dependencies` | Trivy offline, com SBOM CycloneDX opcional via Syft | HIGH/CRITICAL após VEX local; base vencida ou ausência de inventário bloqueia |
| `scan_release_secrets` | Gitleaks CLI | Varre toda a release; histórico adicional quando previsto no plano |
| `verify_deploy_iac` | Checkov offline | Violações, supressões reportadas e falta de cobertura bloqueiam |
| `evaluate_release_gate` | Recibos emitidos na sessão | Falta, erro, duplicação ou recibo de outra sessão não aprova |

## Entradas de confiança

O operador prepara uma cópia imutável, sem `.git`, links, arquivos especiais
ou configurações de supressão da candidata. A montagem `:ro` **não** impede
reescritas pelo host: não monte um checkout em que autores da release ou outros
processos possam escrever durante a análise. Vincule snapshot, imagem por
digest, política e bases ao commit que será promovido. O código do runner e o
plano vêm de origem protegida, **não** da branch da candidata.

Use quatro diretórios distintos: snapshot, política, bases e artefatos. O
diretório de artefatos deve estar vazio, acessível apenas ao job e em volume com
quota. O runner cria um subdiretório privado por execução. A política contém:

- `release.json` (exemplo abaixo), `bandit.yaml`, `checkov.yaml`, `trivy.yaml`,
  `syft.yaml` e `gitleaks.toml`. Use configurações revisadas, sem carregamento
  remoto, plugins da candidata, credenciais, exclusões amplas ou baselines
  herdados. Use `[extend]` com `useDefault = true` no Gitleaks para iniciar com
  as regras do CLI.
- `opengrep-mit/` com catálogo MIT/próprio revisado e manifesto de licença e
  proveniência. O runner não infere a licença de regras pelo arquivo YAML.
  Inclua testes de cobertura para SQLi, execução de comandos, SSRF e
  desserialização; os motores não garantem detectar toda variante.
- Em produção, `pyrefly.toml` e `pysa/` com `taint.config` e modelos `.pysa`.
  Versione os modelos por aplicação e teste fluxos entre módulos antes de
  aceitar o perfil de produção.
- Opcional: `release.openvex.json` revisado, restrito à release e aos produtos
  aplicáveis. Mantenha uma rotina de revisão/expiração de exceções na origem da
  política. Se habilitar histórico, forneça `trusted-history.git`: bare repo
  sanitizado com os refs relevantes, sem hooks, alternates, configuração
  externa ou remotes. Verifique a associação com a release no CI.
- Monte o cache Trivy offline em `trivy/db/` no diretório das bases, com
  `metadata.json` e a base v2 correspondente. Atualize fora do job offline.
  O consumidor bloqueia base de versão incorreta, mais antiga que 72 horas ou
  com data futura.

```json
{
  "release_version": "1.2.3",
  "subpath": "src",
  "lockfile_path": "requirements.txt",
  "iac_path": "deploy",
  "production": true,
  "exclude_tests": false,
  "scan_git_history": false,
  "generate_sbom": true
}
```

Use um lock completo da resolução promovida. São aceitos nomes
`requirements.txt`, `poetry.lock` (com `pyproject.toml` adjacente),
`uv.lock` e `Pipfile.lock`. Para
`requirements.txt`, exporte a resolução completa como `nome==versão`
simples; URLs, includes e intervalos não são auditados como se fossem locks.
`pyproject.toml` sem resolução não é prova de dependências instaladas.
Confirme a cobertura do formato selecionado nas versões fixadas de Trivy e Syft.

## Montagem e uso

Execute em runner Linux com Podman rootless. Antes de montar ou construir,
confirme `podman info`. Use uma imagem base Linux com Python e Git, previamente
verificada e disponível localmente pelo digest. Copie os arquivos do pacote
para um contexto de build temporário fora do checkout e, nele,
prepare `vendor/requirements.lock` com versões e hashes de todas as wheels
(incluindo `mcp`, Bandit, `pyre-check` e Checkov), `vendor/wheels/`,
`vendor/bin/` com Opengrep, Gitleaks, Trivy, Syft e Pyrefly para a arquitetura,
e `vendor/SHA256SUMS` obtido da preparação autenticada do bundle.
O manifesto não deve ser produzido a partir de conteúdo da candidata.
Não versione o bundle. O estágio de instalação valida os hashes sem baixar
dependências; a imagem final não contém o bundle. Para construir:

```sh
podman build --pull=never --network=none --build-arg PYTHON_BASE="$BASE_DIGEST" \
  -f Containerfile.py-sec-mcp -t "$CANDIDATE_IMAGE" .
```

A promoção da imagem para o registro interno ocorre fora do job offline.
Use o digest verificado e pré-carregado no runner. O exemplo
[`mcp_servers.json`](../packages/py-deploy-sec-mcp/mcp_servers.json) recebe
caminhos e digest concretos do orquestrador, não do modelo. Não pressupõe
interpolação de variáveis pelo cliente MCP.

**Gate obrigatório do CI:** lance uma segunda execução, sem sessão MCP e com
diretório de artefatos distinto. Autorize o deploy somente após saída zero do
comando abaixo para o snapshot que será promovido. Um recibo fornecido pelo
agente, texto do modelo ou artefato de sessão anterior não autoriza deploy.

```sh
python3 launch.py verify "$VERIFIED_IMAGE_DIGEST" "$RELEASE_SNAPSHOT" \
  "$TRUSTED_POLICY" "$OFFLINE_DATABASES" "$FRESH_CI_ARTIFACTS"
```

Contêiner com rede desligada, raiz somente leitura, sem capabilities, sem
elevação, usuário não-root e limites de memória, CPU, PIDs, arquivo e tmpfs.
Os binários são chamados por caminho fixo sem shell e sem herdar o ambiente
do runner. A sessão retorna apenas status, contagem, amostra limitada de
identificadores e referências opacas; não retorna trechos, nomes de pacotes,
logs, mensagens do scanner ou achados brutos de segredos. SARIF 2.1.0 registra
todos os achados normalizáveis, inclusive não bloqueantes, sem truncar JSON.
Deliberadamente não preserva snippets, caminhos, mensagens ou traces nativos.
O SBOM é dado não confiável para auditoria; não o injete em prompts.
Saída acima do limite, formato inesperado ou scanner indisponível bloqueiam.
Isso reduz a superfície de injeção, mas não prova ausência de vulnerabilidades.

## Validação

```sh
python3 -B -m unittest discover -s tests -p 'test_py_deploy_sec*.py'
```

Use ambiente virtual com a versão fixada do SDK para incluir o teste stdio.
Antes de uso produtivo, valide o conjunto real de versões com releases de
fixture limpas e bloqueadas: modelos interprocedurais, VEX, lock, histórico,
artefatos e falhas offline. Não substitua essa homologação por testes simulados.
