# Inventario e drift

## Arquivos

- `manifest/sources.lock` — origens vendorizadas (alias, commit, licenca) e
  terceiros pinados (versao/commit, URL, SHA-256).
- `manifest/inventory.json` — gerado; lista cada arquivo distribuidvel com
  tamanho, SHA-256, origem, caminho de origem, commit, licenca e classe de
  seguranca.
- `install/pins.sh` — variaveis de versao/checksum consumidas pelo instalador.

## Geracao

```sh
python3 scripts/build-inventory.py
```

O script percorre `packages/`, `bin/`, `install/` e `docs/`, e **falha** se
encontrar:

- `.env`, `*.pem`, `*.key`, `id_rsa`, `id_ed25519`, `*secret*`, `*token*`,
  `*credential*`;
- `*.log`, `*.pyc`, `*.sqlite`, `*.db`, `*.bak*`;
- diretorios `__pycache__`, `.git`, `.venv`, `node_modules`, `dist`,
  `coverage`, `.report`, `state`, `sessions`, `logs`, `backups`, `cache`.

Assim, o inventario nunca publica segredo nem estado de runtime.

## Schema resumido

```json
{
  "schema_version": 1,
  "toolkit_version": "0.1.0",
  "files": [
    {
      "path": "packages/similarity-python/pyproject.toml",
      "sha256": "...",
      "bytes": 470,
      "mode": "vendored",
      "source": "orca-agent-governance",
      "source_path": "tools/ast-similarity/pyproject.toml",
      "source_commit": "c92086ecd6ba8553b78f526805af05e3491e5552",
      "license": "private",
      "secret_safety": "no-secrets"
    }
  ]
}
```

## Verificacao

```sh
# instalacao contra o inventario
python3 install/verify.py --prefix "$HOME/.local"

# repositorio + instalacao
sh install/verify.sh
```

`install/verify.py`:

- falha se um arquivo instalado estiver ausente ou com SHA-256 diferente;
- avisa se a origem canonica (`orca-agent-governance`) mudou depois do commit
  vendorizado;
- avisa se uma configuracao gerenciada desapareceu;
- avisa se uma ferramenta externa esperada nao esta no `PATH`.

## Politica de drift

Drift **nunca bloqueia**. A origem canonica pode evoluir legitimamente antes do
proximo snapshot. Quando o drift for intencional:

1. copie o arquivo atualizado da origem para `packages/`;
2. atualize `commit` em `manifest/sources.lock`;
3. rode `python3 scripts/build-inventory.py`;
4. valide com `sh tests/run.sh`;
5. publique o snapshot em PR.

## Atualizacao de terceiros

1. escolha a nova versao/commit;
2. recalcule os SHA-256 dos assets usados (macOS arm64/amd64 e Linux
   arm64/amd64);
3. atualize `install/pins.sh`, `manifest/sources.lock`;
4. rode `python3 scripts/build-inventory.py` (o lock entra no inventario);
5. valide em macOS e Ubuntu via CI.
