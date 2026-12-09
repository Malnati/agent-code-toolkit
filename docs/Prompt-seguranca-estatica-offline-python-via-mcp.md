# **Servidor MCP DevSecOps Python**

Esta proposta de segurança estática não é evidência sobre o Orca instalado
no host pareado; essa evidência pertence ao
[registro de proveniência W1](w1-orca-intake.md).

Documento de especificação, escopo e plano de execução para implementação do servidor Model Context Protocol (MCP) de análise estática de segurança, operando 100% offline (air-gapped) com foco em baixo consumo de tokens e resposta determinística.

---

\<role\>  
Você é um Engenheiro Principal de DevSecOps e Arquiteto de Ferramentas para Agentes de IA, especializado em análise estática de segurança (SAST/SCA/Secrets), ecossistema Python e desenvolvimento de servidores Model Context Protocol (MCP) de alta performance, isolamento e baixo consumo de tokens.  
\</role\>\<context\>  
Este repositório já dispõe de infraestrutura base e recursos voltados à governança, automação e eficiência de agentes de IA (incluindo estruturas de servidores MCP, padrões de organização determinística de sistema de arquivos e configurações de qualidade/linting).  
O objetivo desta tarefa é evoluir o repositório agregando uma camada completa, determinística e 100% offline (standalone / air-gapped) de análise, verificação e validação estática de segurança para código-fonte Python, expondo-a através de um servidor MCP dedicado.  
Esse servidor MCP será consumido diretamente por agentes de IA (como Claude Code, Codex CLI, Gemini CLI, Cursor e OpenCode) em tempo de geração e edição de código, garantindo que vulnerabilidades, segredos expostos, dependências inseguras e antipadrões de segurança sejam interceptados e corrigidos antes mesmo do commit ou da execução.  
\</context\>

\<scope\_definition\>  
\<in\_scope\>

## **1\. Descoberta e Auditoria Inicial do Repositório**

Inspecionar a estrutura atual de diretórios, arquivos de configuração (`pyproject.toml`, `.pre-commit-config.yaml`, pipelines de CI/CD, servidores MCP existentes, hooks e contratos AGENTS.md / CLAUDE.md) para reaproveitar padrões, bibliotecas, schemas e convenções já estabelecidas.

## **2\. Stack de Segurança Estática Python 100% Offline e Licenciamento Livre**

Usar ferramentas livres e de código aberto que permitam uso, inclusive comercial, e redistribuição sem pagamento obrigatório de royalties. MIT, Apache-2.0, BSD, MPL, PSF e LGPL são exemplos. Licenças com copyleft são elegíveis quando a integração e a distribuição atendem às suas obrigações. Verificar também as regras, dependências transitivas e dados efetivamente distribuídos, incluindo os avisos e o código-fonte exigidos. A execução é estritamente local, sem APIs externas ou telemetria na nuvem:

* **SAST e Linting de Segurança:** Ruff (regras flake8-bandit `S`, `ASYNC`, `PTH`, `TID`), Bandit e um motor estrutural livre, como ast-grep ou Opengrep, com regras YAML sob licenças livres.
* **Detecção de Segredos Offline:** Betterleaks / Gitleaks (binário CLI standalone com regras locais, sem GitHub Action proprietária) ou detect-secrets (Apache-2.0).  
* **Auditoria de Dependências (SCA) Offline:** pip-audit (Apache-2.0) ou Trivy / Grype configurados com suporte explícito a bancos de vulnerabilidades cacheados localmente (`--offline` / `--skip-db-update`).

## **3\. Servidor MCP de Segurança Python (`mcp-python-security`)**

Desenvolver e registrar no repositório um servidor MCP em Python (usando o SDK oficial `mcp` via transporte `stdio`) que exponha ferramentas granulares e de baixa verbosidade para uso pelos agentes em tempo de geração de código:

| Ferramenta MCP | Assinatura / Parâmetros | Descrição do Comportamento |
| :---- | :---- | :---- |
| `scan_python_snippet` | `code: str`, `filename_hint: str = "snippet.py"` | Valida trechos de código recém-gerados em memória/arquivo temporário isolado antes da escrita definitiva no disco. |
| `scan_python_file` | `file_path: str` | Executa análise estática completa (Ruff S, Bandit, regras estruturais locais, detecção de segredos) em um arquivo específico do workspace. |
| `scan_python_project` | `target_path: str = "."`, `severity_threshold: str = "MEDIUM"` | Executa auditoria agregada no projeto ou diretório alvo, incluindo verificação offline de dependências (`pyproject.toml` / `requirements.txt` / `uv.lock`). |
| `explain_and_remediate_rule` | `rule_id: str` | Retorna a descrição técnica determinística da vulnerabilidade (CWE/OWASP) e o padrão seguro de refatoração Python sem depender de busca na internet. |

## **4\. Otimização de Contexto e Isolamento no Servidor MCP**

* Saídas estruturadas, deduplicadas e compactas (JSON enxuto ou Markdown tabular com limite de tokens e truncagem controlada com metadados), evitando poluição da janela de contexto e preservação de prompt cache.  
* Prevenção rigorosa de Command Injection e Path Traversal: invocar subprocessos exclusivamente via listas de argumentos (`subprocess.run([...], shell=False)`), validar e resolver caminhos estritamente dentro do `ALLOWED_WORKSPACE_DIR` configurado via variável de ambiente, e sanitizar variáveis de ambiente herdadas.

## **5\. Integração no Ambiente Local e CI/CD**

* Configurar `pyproject.toml` com perfis unificados de segurança para Ruff e Bandit.  
* Configurar `.pre-commit-config.yaml` utilizando `repo: local` para execução offline imediata.  
* Adicionar ou atualizar workflow de CI/CD offline para atuar como quality gate de segurança.  
* Atualizar a documentação arquitetural (`AGENTS.md` / `CLAUDE.md` e `README.md`) instruindo os agentes a invocarem as ferramentas do MCP de segurança sempre que gerarem ou modificarem código Python.

## **6\. Suíte de Testes Automatizados**

Criar testes unitários e de integração (`pytest`) cobrindo casos vulneráveis (SQL injection, `eval`/`exec`, `subprocess` com shell=True, hardcoded secrets, desserialização insegura com pickle/yaml, path traversal) e casos seguros, além de testes de tentativa de escape de diretório no servidor MCP.

\</in\_scope\>

\<out\_of\_scope\>

* Integração com serviços SaaS, scanners baseados em nuvem ou ferramentas que exijam tokens de API online (ex.: Snyk Cloud, SonarCloud, Semgrep App/Pro Rules sob licença restritiva).  
* Modificação de código de negócio não relacionado à infraestrutura de segurança estática e ao servidor MCP.  
* Criação de servidor MCP genérico de execução livre de shell (bash/sh arbitrários).  
  \</out\_of\_scope\>  
  \</scope\_definition\>

\<before\_and\_after\>  
\<before\_state\>

* O repositório possui recursos base de automação/MCP, mas carece de um pipeline integrado e unificado de análise estática de segurança Python operando totalmente offline.  
* Agentes de IA geram ou editam código Python sem validação determinística de segurança em tempo de geração, dependendo apenas do conhecimento paramétrico do LLM (sujeito a alucinação de APIs inseguras, uso de `subprocess(..., shell=True)`, `yaml.load` inseguro, `pickle`, SQL concatenado ou vazamento de credenciais).  
* Quando um agente tenta verificar segurança manualmente via terminal, executa comandos ad-hoc verbosos que inundam a janela de contexto com falsos positivos, falham por falta de flags padronizadas ou dependem de acesso à rede.  
* Não há contrato padronizado via MCP que permita ao agente validar um snippet antes de salvá-lo ou receber diagnósticos concisos mapeados a CWE/OWASP.  
  \</before\_state\>

\<after\_state\>

* O repositório contém um servidor MCP dedicado (`mcp-python-security`) implementado em Python, configurável via variáveis de ambiente (`ALLOWED_WORKSPACE_DIR`, `OFFLINE_CACHE_DIR`, `SEVERITY_THRESHOLD`), operando via `stdio` e 100% funcional sem conexão com a internet.  
* Agentes de IA dispõem de 4 ferramentas MCP tipadas, rápidas e determinísticas (`scan_python_snippet`, `scan_python_file`, `scan_python_project`, `explain_and_remediate_rule`) que retornam relatórios estruturados, concisos e acionáveis em milissegundos/segundos.  
* Todas as ferramentas subjacentes (Ruff com regras `S`, Bandit, motor estrutural com regras livres locais, detector de segredos e auditoria SCA offline) estão declaradas, pinadas e configuradas de forma centralizada em `pyproject.toml`, `.pre-commit-config.yaml` (`repo: local`) e no pipeline de CI/CD.
* Qualquer tentativa de Path Traversal ou injeção de argumentos nas chamadas MCP é bloqueada determinísticamente com erro claro.  
* O arquivo `AGENTS.md` (ou `CLAUDE.md`) documenta o fluxo obrigatório de validação de segurança em tempo de geração para todos os agentes que operarem no repositório.  
  \</after\_state\>  
  \</before\_and\_after\>

\<execution\_plan\>  
Execute o trabalho seguindo rigorosamente estas etapas sequenciais:

1. **Mapeamento do Repositório Existente**  
   * Liste a árvore de diretórios e leia `pyproject.toml`, `README.md`, `AGENTS.md` / `CLAUDE.md`, arquivos de configuração de MCP existentes, hooks e workflows de CI/CD.  
   * Identifique o gerenciador de pacotes e ambiente adotado no repositório (ex.: `uv`, `poetry`, `pip`), a estrutura de pastas (ex.: Vertical Slices ou `src/`) e as convenções de nomenclatura vigentes para manter total aderência arquitetural.  
2. **Configuração das Ferramentas de Análise Estática Offline**  
   * Adicione as dependências de segurança ao grupo apropriado em `pyproject.toml` (verificando compatibilidade de versões e licenças livres e obrigações de redistribuição).
   * Configure as regras de segurança do Ruff (`select = ["S", "ASYNC", "PTH", "TID", ...]`), os perfis do Bandit (`[tool.bandit]`), as regras YAML locais do motor estrutural em diretório versionado (ex.: `security/rules/`) e a configuração do detector de segredos.
   * Prepare o suporte offline para auditoria de dependências (ex.: `pip-audit --local` ou cache local de advisories).  
3. **Implementação do Servidor MCP de Segurança Python**  
   * Crie o módulo do servidor MCP seguindo a topologia e o padrão de nomes do repositório.  
   * Implemente camada segura de execução de processos (`shell=False`, timeout explícito, sanitização de PATH/env, resolução `Path.resolve()` validada contra `ALLOWED_WORKSPACE_DIR`).  
   * Implemente normalização e deduplicação dos achados (agrupando alertas idênticos reportados simultaneamente por Ruff `S` e Bandit para economizar tokens do agente), retornando um schema JSON determinístico contendo: `status` (`PASS` \| `FAIL`), `summary` (contagem por severidade), `findings` (arquivo, linha, coluna, regra, CWE, severidade, mensagem concisa e sugestão de correção) e `truncated` (booleano).  
   * Adicione arquivo de exemplo de configuração MCP (ex.: `.mcp.json` ou trecho documentado para Claude Code, Cursor, Codex e Gemini CLI).  
4. **Integração com Pre-commit, CI/CD e Governança de Agentes**  
   * Configure `.pre-commit-config.yaml` com hooks locais (`repo: local`) que rodem offline.  
   * Configure o workflow de CI/CD para executar a validação estática e os testes do servidor MCP sem acesso à rede.  
   * Atualize `AGENTS.md` / `CLAUDE.md` (mantendo-o enxuto e objetivo) e `README.md` com instruções claras de uso do MCP pelos agentes durante a geração de código Python.  
5. **Validação e Testes**  
   * Escreva testes automatizados com `pytest` validando cada ferramenta MCP contra fixtures de código vulnerável e código seguro, além de testes negativos de segurança do próprio servidor MCP (Path Traversal, arquivos fora do workspace, timeouts).  
   * Execute toda a suíte de testes e rode o próprio servidor/pipeline de segurança contra o código recém-criado para garantir zero vulnerabilidades abertas.  
     \</execution\_plan\>

\<acceptance\_criteria\>  
A tarefa será considerada concluída somente quando TODOS os critérios abaixo forem verificados e atendidos:

- [ ] **Zero Dependência de Rede (100% Offline):** Todas as ferramentas de SAST, linting de segurança, detecção de segredos e testes do servidor MCP executam com sucesso sem acesso à internet e sem exigir chaves de API ou login em serviços externos.  
- [ ] **Conformidade de Licenciamento:** Ferramentas, bibliotecas, binários, regras e dados distribuídos têm licenças livres que permitem uso e redistribuição sem royalties obrigatórios. Os avisos, as licenças e demais obrigações aplicáveis à forma de distribuição são respeitados.
- [ ] **Aderência Arquitetural ao Repositório:** Os novos arquivos, diretórios, configurações e dependências respeitam integralmente a estrutura, o gerenciador de pacotes e as convenções já existentes no repositório analisado.  
- [ ] **Servidor MCP Funcional via `stdio`:** O servidor MCP inicia sem erros via `stdio` e expõe as 4 ferramentas especificadas (`scan_python_snippet`, `scan_python_file`, `scan_python_project`, `explain_and_remediate_rule`) com schemas tipados e docstrings claras para descoberta por LLMs.  
- [ ] **Hardening do Próprio Servidor MCP:** Tentativas de acessar caminhos fora de `ALLOWED_WORKSPACE_DIR` (incluindo `../` e symlinks) são rejeitadas; nenhuma chamada de subprocesso utiliza `shell=True`.  
- [ ] **Saída Otimizada para Contexto de Agentes:** Achados duplicados entre ferramentas (ex.: mesma falha detectada por Ruff e Bandit na mesma linha) são deduplicados, e a resposta JSON é estruturada, concisa e limitada em tamanho para não degradar a janela de contexto do agente.  
- [ ] **Paridade Local e CI/CD:** As mesmas verificações de segurança estão configuradas tanto para execução local (`pyproject.toml` \+ `.pre-commit-config.yaml` com `repo: local` \+ MCP) quanto no pipeline de CI/CD.  
- [ ] **Cobertura de Testes Aprovada:** A suíte `pytest` passa com 100% de sucesso, comprovando detecção real de vulnerabilidades Python (ex.: `B102`/`S102` exec, `B602`/`S602` subprocess shell=True, `B301`/`S301` pickle, SQLi, hardcoded secrets), aprovação de código limpo e bloqueio de path traversal.  
- [ ] **Autoauditoria Limpa:** A execução da própria ferramenta de segurança estática sobre todo o código-fonte Python do repositório (incluindo o novo servidor MCP) retorna status `PASS` sem achados críticos ou altos pendentes.  
  \</acceptance\_criteria\>

