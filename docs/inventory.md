# Inventario e verificacao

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
