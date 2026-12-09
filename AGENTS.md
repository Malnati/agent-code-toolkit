# Agent instructions

- Use the existing checkout and the repository's uv and npm lockfiles.
- Before writing generated Python, call `scan_python_snippet` on the proposed code.
- After editing Python, call `scan_python_file` on affected files. Use
  `explain_and_remediate_rule` for findings and rerun checks after fixes.
- Before committing Python or dependency changes, call `scan_python_project`
  or run `sh scripts/check-python-security.sh` with the prepared tools and database.
- See [offline Python security](docs/python-security.md) for setup and MCP registration.

## Publicação e atualização da VPS

1. Faça a correção em uma branch no clone do macOS. Execute as análises de
   segurança, os testes e a verificação do inventário antes do commit.
2. Faça commit e push, abra um PR para `main` e acompanhe os checks. Faça
   squash merge depois que passarem e registre o SHA publicado em `main`.
3. Por SSH como `orca`, confirme o remoto, a branch `main` e a árvore limpa no
   clone da VPS. Execute `fetch` e `pull --ff-only` e confira se o `HEAD`
   corresponde ao SHA publicado.
4. Execute a simulação do instalador oficial desse commit para obter o hash
   de aprovação. Aplique o upgrade conforme as regras abaixo e confira o
   diagnóstico, os hashes instalados e as regras geradas para o Codex.
5. Confira os checks pós-merge e repita os cenários pelo Orca pareado no
   macOS. Verifique por SSH os comandos, as saídas e os códigos no log do Codex.

## Acesso à VPS

Execute diretamente as etapas autorizadas, usando o Orca no macOS para a sessão
pareada e SSH para conferir a VPS e os logs. Use o registro da sessão Codex quando
precisar confirmar um comando ou sua saída. Peça intervenção do operador apenas
quando a etapa exigir root ou autorização humana.

Em `.tmp/vps.md`, mantenha somente o motivo breve da intervenção e a única
linha de comando vigente. Inclua o destino do log na mesma frase do motivo
quando for necessário. Registre o resultado da verificação na conversa.

1. Quando uma etapa exigir intervenção humana ou privilégios de root, prepare
   os passos autorizados e entregue uma única linha de terminal pronta para
   copiar e colar. Explique por que a intervenção é necessária, o que o comando
   faz e onde o log será gravado. Respeite as proteções de arquivos e as
   exigências de autorização também nas etapas executadas pelo operador.
2. Antes de alterar arquivos na VPS, procure um script existente no projeto.
   Se for necessário criar um script, use o interpretador Python do projeto,
   siga as regras de segurança Python acima e use TDD para cobrir a operação
   inteira. Escreva testes unitários com mocks para evitar integrações reais e
   use arquivos temporários para testar alterações. Cubra todos os fluxos de
   sucesso e pelo menos dois fluxos de erro para cada fluxo de sucesso.
3. Execute a linha em um subshell, use caminhos absolutos entre aspas e
   condicione as etapas dependentes ao sucesso das anteriores. Se o `cd`
   falhar, interrompa a operação. Crie um log privado e exclusivo com
   `umask 077` e `mktemp` antes de executar a operação. Redirecione stdout e
   stderr para o log e garanta que o comando e o script mantenham segredos
   fora dessas saídas. Preserve o código de saída da operação e mostre no
   terminal apenas esse código e, quando criado, o caminho do log.
4. Nos relatórios e nas mensagens geradas pela tarefa, resuma a ocorrência,
   indique o nível (erro, aviso, informação ou depuração) e diga qual ação o
   operador deve tomar a seguir. Aplique a regra também a mensagens de
   interface e de integrações. Nos scripts, emita um resumo em vez do
   rastreamento completo da execução. A linha de terminal usa o resumo
   restrito do item anterior.
5. Quando precisar do operador, encerre a mensagem na conversa com **Próximo passo:**.
   Peça que execute a linha, confirme quando terminar e informe o caminho do log caso
   você não possa localizá-lo. Após o retorno, leia o log e confirme que a etapa foi
   concluída antes de prosseguir. Se houver falha, diagnostique a causa antes de
   recomendar outra execução.

Neste modelo para `sh`, substitua os caminhos pelos valores absolutos reais na
VPS e use o interpretador Python do projeto. O log é criado em `/tmp`.

```sh
( if umask 077 2>/dev/null && log=$(mktemp "/tmp/agent-code-toolkit-vps.XXXXXXXX" 2>/dev/null); then rc=0; ( cd "/caminho/absoluto/do/projeto" || { rc=$?; printf '%s\n' 'ERRO: Falha ao acessar o diretório do projeto. Confira o caminho e as permissões de acesso.' >&2; exit "$rc"; }; "/caminho/absoluto/do/projeto/.venv/bin/python" "/caminho/absoluto/do/projeto/scripts/intervencao.py" ) 2>/dev/null >"$log" 2>&1 || rc=$?; printf 'Código de saída: %s\nLog: %s\n' "$rc" "$log"; else rc=$?; printf 'Código de saída: %s\n' "$rc"; fi; exit "$rc" )
```
