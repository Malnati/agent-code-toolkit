# Arquitetura

A arquitetura abaixo descreve o toolkit, não o serviço Orca do host pareado;
consulte o [registro de proveniência W1](w1-orca-intake.md) para identificar
o artefato instalado do host.

`agent-code-toolkit` contem e mantem os componentes proprios sob MIT.

```text
packages/ + bin/ + install/ + manifest/
                 |
          install/install.sh
                 |
<prefix>/lib/agent-code-toolkit + <prefix>/bin + configuracao dos agentes
```

O analisador Python usa Tree-sitter. O analisador TypeScript usa a Compiler API,
AST 3-grams e Jaccard exato. MANTIS valida nomes e conteudo em repositorios que
optam pelo guard com `.ls-lint.yml`. Templates Python e TypeScript ficam no pacote.

O perfil minimal instala analisadores, MANTIS e ferramentas de lint.
Full registra os MCPs publicos ast-grep
e serena. Servidores adicionais sao configurados explicitamente pelo usuario.

O instalador usa prefixo de usuario, backups e blocos gerenciados. JSON invalido
falha fechado; downloads de binarios com hash divergente sao recusados.
`doctor` confere hashes instalados. O inventario e deterministico e nao consulta
repositorios externos. Nao ha codigo de terceiros vendorizado; os pins e avisos
estao em `manifest/sources.lock` e `THIRD_PARTY_NOTICES.md`.
