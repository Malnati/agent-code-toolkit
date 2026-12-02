# Pins e atualizacao

## Tabela de pins

| Componente | Pin | Verificacao |
| --- | --- | --- |
| `orca-agent-governance` | `c92086ecd6ba8553b78f526805af05e3491e5552` | origem vendorizada |
| `ai-memory` | `3.6.5` | `uv tool install ai-memory==3.6.5` |
| `ls-lint` | `2.3.2` | SHA-256 por plataforma |
| `ast-grep` | `0.51.3` | SHA-256 por plataforma |
| `ast-grep-mcp` | `51d5a23f025c73c02032a98748dc06942548c5e1` | commit no `uvx --from` |
| `serena` | `46f5dca7a0847be965bee988b4efa3ca14cedb3b` | commit no `uvx --from` |
| `genui-kit` | `bb6c16fe3489d217dfbf03a60544d003ba83bc34` | binario local, sem copia |
| `ruff` | `0.17.6` | `uv tool install` |
| `basedpyright` | `1.40.2` | `uv tool install` |
| `rtk` | `1.2.1` | metadado (sem copia) |
| Python | `>=3.12` | `check` |
| Node.js | `>=22.18` | `check` |

## Onde ficam

- `install/pins.sh` — consumido pelo shell do instalador.
- `manifest/sources.lock` — consumido pelo gerador de inventario e pela
  documentacao.
- `install/render_config.py` — commits de `ast-grep-mcp` e `serena` usados nos
  comandos MCP.

Ao atualizar, mantenha os tres em sincronia. `tests/run.sh` verifica que
`manifest/inventory.json` e reproduzivel a partir dos arquivos atuais.

## Checksums

Os assets de `ls-lint` e `ast-grep` sao verificados antes de qualquer
instalacao. Divergencia descarta o download e interrompe o comando com
`Proximo passo`. Nunca desative essa verificacao para "resolver" um erro de
rede: o checksum e a garantia de integridade.

## Por que nao copiar terceiros

- reduz superficie de licenca e de manutencao;
- evita versionar codigo de terceiros dentro de um repositorio privado;
- mantem atualizacao explicita e auditavel;
- o snapshot continua pequeno e reproduzivel.

## RTK

`rtk` entra apenas como metadado de versao. Nenhum binario, estado, cache ou
configuracao de runtime e copiado.
