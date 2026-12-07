# Segurança Python offline via MCP

O pacote `packages/mcp-python-security` expõe quatro ferramentas via MCP stdio
usando o SDK oficial e também funciona como CLI. Ruff e Bandit verificam padrões
Python. O ast-grep aplica regras MIT do próprio toolkit. detect-secrets faz
detecção local com verificações remotas desativadas. Trivy audita versões Python
usando uma cópia local do banco de vulnerabilidades.

A análise estrutural reutiliza o ast-grep do toolkit. Ferramentas livres sob
licenças como LGPL também são elegíveis, desde que a distribuição cumpra as
obrigações aplicáveis. Regras adicionais podem ser versionadas em
`packages/mcp-python-security/src/mcp_python_security/rules`.

## Preparação

Em uma máquina conectada, com Python 3.12, uv, curl, unzip e tar:

```sh
export PYTHON_SECURITY_TOOL_DIR="/caminho/absoluto/security-bin"
export OFFLINE_CACHE_DIR="/caminho/absoluto/trivy-cache"
uv sync --locked --python 3.12 --project packages/mcp-python-security
sh scripts/setup-python-security-tools.sh
```

O script verifica os hashes dos binários fixados e provisiona o banco Trivy.
Para provisionar uma máquina isolada, transfira esses dois diretórios e o cache
uv de uma máquina compatível. No isolamento, execute
`uv sync --offline --locked --python 3.12 --project packages/mcp-python-security`
com o cache uv transferido e um Python local. Atualize o banco periodicamente
durante o provisionamento. A análise representa os avisos da cópia local.

A auditoria usa `uv.lock`, `requirements.txt` ou dependências fixadas no
`pyproject.toml`. Para esse último, um `uv.lock` adjacente tem precedência.
Gere um lockfile para versões abertas, fontes diretas ou dependências
dinâmicas. Para requirements, forneça um arquivo resolvido com linhas
`nome==versão`. Inclua as transitivas no lockfile ou requirements para
auditá-las. Projetos com dependências e sem banco retornam erro em vez de PASS.

## Registro MCP

Use o executável da venv diretamente para impedir que o cliente tente instalar
dependências ao iniciar o servidor. Substitua os caminhos abaixo pelos caminhos
absolutos da sua instalação.

Para Claude Code (`.mcp.json`), Cursor (`.cursor/mcp.json`) e Gemini CLI
(`.gemini/settings.json`), use um bloco `mcpServers` como este:

```json
{
  "mcpServers": {
    "mcp-python-security": {
      "command": "/checkout/packages/mcp-python-security/.venv/bin/mcp-python-security",
      "env": {
        "ALLOWED_WORKSPACE_DIR": "/workspace/projeto",
        "PYTHON_SECURITY_TOOL_DIR": "/opt/security/bin",
        "OFFLINE_CACHE_DIR": "/opt/security/trivy-cache"
      }
    }
  }
}
```

Para Codex, adicione a `config.toml`:

```toml
[mcp_servers.mcp-python-security]
command = "/checkout/packages/mcp-python-security/.venv/bin/mcp-python-security"

[mcp_servers.mcp-python-security.env]
ALLOWED_WORKSPACE_DIR = "/workspace/projeto"
PYTHON_SECURITY_TOOL_DIR = "/opt/security/bin"
OFFLINE_CACHE_DIR = "/opt/security/trivy-cache"
```

Para OpenCode, adicione a `opencode.json`:

```json
{
  "mcp": {
    "mcp-python-security": {
      "type": "local",
      "command": ["/checkout/packages/mcp-python-security/.venv/bin/mcp-python-security"],
      "environment": {
        "ALLOWED_WORKSPACE_DIR": "/workspace/projeto",
        "PYTHON_SECURITY_TOOL_DIR": "/opt/security/bin",
        "OFFLINE_CACHE_DIR": "/opt/security/trivy-cache"
      }
    }
  }
}
```

## Uso

- `scan_python_snippet` recebe código Python antes da gravação no workspace.
- `scan_python_file` verifica um arquivo `.py` ou `.pyi`.
- `scan_python_project` adiciona a auditoria das dependências locais.
- `explain_and_remediate_rule` dá a remediação e o CWE das regras no catálogo local.

Caminhos relativos são interpretados a partir de `ALLOWED_WORKSPACE_DIR`.
A análise usa uma cópia temporária e ignora symlinks durante a descoberta do
projeto. O servidor não executa o código recebido. As respostas omitem trechos
de código e valores de segredos. A contagem inclui todas as severidades.
A lista é filtrada pelo limiar e limitada a 30 achados e cerca de 9 KB. O
campo `omitted` informa quantos achados acima do limiar ficaram de fora.

Configure `SEVERITY_THRESHOLD` para alterar o padrão `MEDIUM`. O projeto aceita
`LOW`, `MEDIUM`, `HIGH` e `CRITICAL`; `MEDIUM` usa o padrão do servidor quando
há uma configuração explícita no ambiente.

## Verificação local e CI

```sh
packages/mcp-python-security/.venv/bin/python -m pytest -q packages/mcp-python-security/tests
sh scripts/check-python-security.sh
```

O hook local `python-security` chama o mesmo comando do pipeline. Caso use
pre-commit, prepare-o previamente e rode `pre-commit run python-security --all-files`.
O gate falha para achados HIGH/CRITICAL e para verificações incompletas.
A CI provisiona ferramentas e dados antes de executar testes e auditoria em um
namespace de rede isolado.
