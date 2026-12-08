## MANTIS — perfil restrito Codex/Orca

- Padrões sintáticos: use `ast-grep.find_code` ou `ast-grep.find_code_by_rule`.
- Símbolos, referências e descoberta semântica: use Serena.
- Busca literal: limite `grep` ou `rg` a arquivos textuais explícitos. Não use `find` para substituir navegação semântica.
- Segurança Python local: confira `scan_python_snippet`, `scan_python_file` e `scan_python_project` para trecho, arquivo e projeto, respectivamente.
- Release TypeScript, imagem ou contêiner: confira o gate correspondente e use-o apenas no escopo declarado.
- Se a ferramenta ou o contrato não estiver confirmado, confira as ferramentas desta sessão; não substitua por scanner ou busca estrutural via shell.
- Após a edição, corrija apontamentos de nomenclatura, formato e estilo. Validação incompleta não equivale a aprovação; rode as verificações restantes na CI isolada.
