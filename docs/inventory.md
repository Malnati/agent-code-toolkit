# Inventario e verificacao

Os hashes do inventário identificam arquivos distribuídos pelo toolkit, não
o artefato Orca instalado no host pareado; consulte o
[registro de proveniência W1](w1-orca-intake.md).

`manifest/sources.lock` registra a fonte MIT do toolkit e dependencias externas.
`manifest/inventory.json` registra caminhos relativos, bytes e SHA-256 dos
componentes distribuidos. `source_commit: worktree` identifica um snapshot de
conteudo: os hashes sao a referencia deterministica, sem depender de outro clone.

```sh
python3 scripts/build-inventory.py
sh install/verify.sh --prefix ./temporary-prefix
python3 install/verify.py --prefix ./temporary-prefix
```

A geracao nao consulta Git nem diretorios externos. Caminhos com aparencia de
segredo sao recusados e diretorios de runtime/cache sao ignorados. Isso nao
substitui uma varredura de segredos no conteudo e no historico.

O verificador sempre confere arquivos instalados. `--source-repo ./checkout`
habilita avisos de drift contra um checkout explicitamente escolhido pelo usuario;
`--installed-only` desabilita esses avisos, sem ignorar hashes instalados.
Nenhum clone e descoberto automaticamente. Drift de fonte gera apenas aviso;
arquivos instalados ausentes ou alterados causam falha.

Ao mudar codigo, regenere o inventario e valide sua reproducibilidade. Para
atualizar terceiros, atualize pins e checksums e valide em Linux e macOS no CI.

## Inventário funcional de MCP

O catálogo canônico é [`manifest/mcp.json`](../manifest/mcp.json). A chave do
recurso é `servidor/ferramenta`; o separador não faz parte do nome da chamada.
**Entradas** são argumentos MCP e, quando indicado, campos do plano confiável
definido pelo operador. **Saídas** são os campos que o próximo consumidor recebe.
**Produto** descreve a operação aplicada às entradas.

<!-- BEGIN mcp-inventory -->
| Recurso | Entradas | Saídas | Produto |
| --- | --- | --- | --- |
| `deploy-security-gate/lint_container_definitions` | `{}` (sem argumentos MCP); plano: definitions, políticas | `check`, `report_id`, `status`, `engines` | Validar definições de contêiner e serviços. |
| `deploy-security-gate/validate_podman_quadlets` | `{}` (sem argumentos MCP); plano: quadlet_dir, políticas | `check`, `report_id`, `status`, `engines` | Gerar e verificar unidades Quadlet temporárias sem iniciar serviços. |
| `deploy-security-gate/scan_release_secrets` | `{}` (sem argumentos MCP); plano: snapshot, scan_git_history, histórico confiável quando habilitado | `check`, `report_id`, `status`, `engines` | Inspecionar arquivos e histórico previsto sem revelar valores detectados. |
| `deploy-security-gate/audit_candidate_image` | `{}` (sem argumentos MCP); plano: image_tar_path, image_tar_sha256, bases offline | `check`, `report_id`, `status`, `engines` | Conferir o digest, auditar a imagem e gerar o SBOM. |
| `deploy-security-gate/verify_iac_and_scripts` | `{}` (sem argumentos MCP); plano: iac_path, políticas | `check`, `report_id`, `status`, `engines` | Analisar scripts e validar a infraestrutura declarada. |
| `deploy-security-gate/evaluate_deployment_gate` | `release_id` (string, obrigatório), `reports` (lista de cinco IDs da mesma sessão, obrigatório) | `verdict`, `reason`, `blocked_checks` | Validar os recibos e calcular o veredito consolidado. |
| `py-deploy-sec-mcp/scan_python_sast` | `subpath` (string, obrigatório), `exclude_tests` (boolean, padrão `false`); plano: políticas | `report_id`, `status`, `engines` | Analisar o código Python no escopo aprovado. |
| `py-deploy-sec-mcp/run_pysa_taint_audit` | `subpath` (string, obrigatório); plano: modelos revisados | `report_id`, `status`, `engines` | Analisar fluxos de dados conforme os modelos aprovados. |
| `py-deploy-sec-mcp/audit_python_dependencies` | `lockfile_path` (string, obrigatório), `generate_sbom` (boolean, padrão `true`); plano: bases offline, política | `report_id`, `status`, `engines` | Auditar dependências fixadas e, quando previsto, gerar SBOM. |
| `py-deploy-sec-mcp/scan_release_secrets` | `subpath` (string, padrão `"."`), `scan_git_history` (boolean, padrão `false`); plano: snapshot, histórico confiável quando habilitado | `report_id`, `status`, `engines` | Inspecionar todo o snapshot e o histórico previsto sem revelar valores. |
| `py-deploy-sec-mcp/verify_deploy_iac` | `iac_path` (string, obrigatório); plano: política | `report_id`, `status`, `engines` | Validar a infraestrutura sem acesso à rede. |
| `py-deploy-sec-mcp/evaluate_release_gate` | `release_version` (string, obrigatório), `reports` (lista de IDs da sessão: cinco em produção, quatro fora, obrigatório) | `verdict`, `gate_passed`, `reason`, `blocked_checks`, `remediation` | Calcular o veredito dos recibos exigidos pela política da release. |
| `ts-deploy-sec-mcp/verify_ts_types_and_lint` | `{}` (sem argumentos MCP); plano: subpath, tsconfig_path | `gate_passed`, `status`, `checks`, `release_digest`, `artifact_id` | Verificar tipos e executar lint. |
| `ts-deploy-sec-mcp/scan_ts_sast_taint` | `{}` (sem argumentos MCP); plano: subpath, regras de análise | `gate_passed`, `status`, `checks`, `release_digest`, `artifact_id` | Analisar o fluxo de dados dentro dos arquivos. |
| `ts-deploy-sec-mcp/scan_release_secrets` | `{}` (sem argumentos MCP); plano: snapshot, scan_git_history, histórico confiável quando habilitado | `gate_passed`, `status`, `checks`, `release_digest`, `artifact_id` | Inspecionar arquivos e histórico previsto sem revelar valores. |
| `ts-deploy-sec-mcp/audit_ts_supply_chain` | `{}` (sem argumentos MCP); plano: subpath, lockfile_path, generate_sbom, base offline | `gate_passed`, `status`, `checks`, `release_digest`, `artifact_id` | Auditar dependências e licenças e gerar SBOM quando previsto. |
| `ts-deploy-sec-mcp/verify_deploy_iac_and_image` | `{}` (sem argumentos MCP); plano: iac_path, image_tar_path, image_sha256, base offline | `gate_passed`, `status`, `checks`, `release_digest`, `artifact_id` | Validar a infraestrutura, conferir o digest e auditar a imagem. |
| `ts-deploy-sec-mcp/evaluate_deployment_gate` | `{}` (sem argumentos MCP); plano: plano completo; não aceita recibos do cliente | `gate_passed`, `status`, `checks`, `release_digest`, `artifact_id` | Reexecutar as cinco verificações e calcular o resultado da release. |
<!-- END mcp-inventory -->

Os dois gates Python retornam IDs da sessão para seus agregadores; resultados
fora do escopo aprovado podem retornar `report_id: null` no gate Python de
aplicação. O recibo TypeScript completo acrescenta `checks`, `release_digest` e
`artifact_id`; falha de preparação ou rejeição pode retornar apenas
`gate_passed` e `status`. Referências apontam para artefatos privados e nenhum
resultado MCP autoriza promoção por si só.

**Terceiros:** `ast-grep` e `serena` não compõem a contagem das 18 ferramentas
próprias. Seus commits estão em [`sources.lock`](../manifest/sources.lock).
