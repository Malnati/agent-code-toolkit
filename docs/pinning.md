# Pins e atualizacao

Os pins abaixo fixam dependências do toolkit, não a revisão do Orca
instalado no host pareado; consulte o
[registro de proveniência W1](w1-orca-intake.md).

## Tabela de pins

| Componente | Pin | Verificacao |
| --- | --- | --- |
| `ls-lint` | `2.3.2` | SHA-256 por plataforma |
| `ast-grep` | `0.51.3` | SHA-256 por plataforma |
| `ast-grep-mcp` | `51d5a23f025c73c02032a98748dc06942548c5e1` | SHA-256 do arquivo do commit e lock upstream |
| `serena` | `46f5dca7a0847be965bee988b4efa3ca14cedb3b` | SHA-256 do arquivo do commit e lock upstream |
| `ruff` | `0.17.6` | `uv tool install` |
| `basedpyright` | `1.40.2` | `uv tool install` |
| Python | `>=3.12` | `check` |
| Node.js | `>=22.18` | `check` |

## Onde ficam

- `install/pins.sh` — consumido pelo shell do instalador.
- `manifest/sources.lock` — consumido pelo gerador de inventario e pela
  documentacao.
- `install/mcp_dependencies.py` — importa os pins desse manifesto para montar
  o plano, aceita apenas origens verificadas e fixa as wheels de build da Serena.

Ao atualizar, mantenha os tres em sincronia. `tests/run.sh` verifica que
`manifest/inventory.json` e reproduzivel a partir dos arquivos atuais.

## Checksums

Os assets de `ls-lint` e `ast-grep` sao verificados antes de qualquer
instalacao. Divergencia descarta o download e interrompe o comando com
`Proximo passo`. Nunca desative essa verificacao para "resolver" um erro de
rede: o checksum e a garantia de integridade.

## Por que nao copiar terceiros

- reduz superficie de licenca e de manutencao;
- evita versionar codigo de terceiros dentro de um repositorio do toolkit;
- mantem atualizacao explicita e auditavel;
- o snapshot continua pequeno e reproduzivel.
