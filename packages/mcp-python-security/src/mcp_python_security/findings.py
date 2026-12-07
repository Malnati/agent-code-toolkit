"""Stable rule metadata and bounded, source-free reports."""

import json
import re

LEVELS = ("LOW", "MEDIUM", "HIGH", "CRITICAL")
RULES = {
    "S102": ("95", "HIGH", "Execução dinâmica de código.", "Substitua exec por chamadas explícitas."),
    "S603": ("78", "MEDIUM", "Argumentos potencialmente inseguros em subprocesso.", "Use um executável confiável e valide cada argumento."),
    "S607": ("426", "MEDIUM", "Executável de subprocesso com caminho parcial.", "Use o caminho absoluto de um executável confiável."),
    "S324": ("328", "MEDIUM", "Algoritmo de hash fraco para uso de segurança.", "Use SHA-256 ou um algoritmo específico para armazenamento de senhas."),
    "S311": ("338", "MEDIUM", "Gerador pseudoaleatório inadequado para segredos.", "Use o módulo secrets para valores de segurança."),
    "S307": ("95", "HIGH", "Avaliação dinâmica de código.", "Use um parser de dados como json.loads."),
    "S105": ("798", "HIGH", "Credencial literal.", "Carregue a credencial de um gerenciador de segredos e revogue o valor exposto."),
    "S106": ("798", "HIGH", "Credencial literal em argumento.", "Injete uma credencial em tempo de execução."),
    "S107": ("798", "HIGH", "Credencial literal em valor padrão.", "Exija uma credencial em tempo de execução."),
    "S301": ("502", "HIGH", "Desserialização insegura com pickle.", "Use JSON com validação de esquema."),
    "S506": ("502", "HIGH", "Desserialização YAML insegura.", "Use yaml.safe_load e valide o esquema."),
    "S602": ("78", "HIGH", "Subprocesso intermediado pelo shell.", "Passe uma lista de argumentos e use shell=False."),
    "S608": ("89", "HIGH", "Construção dinâmica de SQL.", "Use consultas parametrizadas pelo driver."),
    "PY_PATH_INPUT": ("22", "HIGH", "Caminho recebido diretamente da entrada.", "Resolva o caminho e verifique que permanece dentro do diretório permitido."),
    "SECRET": ("798", "HIGH", "Possível segredo embutido.", "Revogue o segredo e injete o substituto em tempo de execução."),
}
ALIASES = {"PY_SQL_DYNAMIC": "S608", "PY_YAML_LOADER": "S506"}
RULE_ID = re.compile(r"[A-Za-z0-9_.-]{1,100}")


def canonical(rule: str) -> str:
    if re.fullmatch(r"B\d{3}", rule):
        return "S" + rule[1:]
    return ALIASES.get(rule, rule)


def explain(rule: str) -> dict:
    rule = canonical(rule.strip().upper())
    if rule not in RULES:
        return {"status": "FAIL", "error": "Regra sem explicação local."}
    cwe, severity, message, suggestion = RULES[rule]
    return {"status": "PASS", "rule": rule, "cwe": "CWE-" + cwe,
            "severity": severity, "message": message, "suggestion": suggestion}


def finding(file, line, column, rule, severity, cwe=None):
    rule = canonical(rule)
    if not RULE_ID.fullmatch(rule):
        raise ValueError("Identificador de regra inválido.")
    message = "Revise o achado do analisador local."
    suggestion = "Consulte a documentação local da regra."
    if rule in RULES:
        cwe, severity, message, suggestion = RULES[rule]
    return {"file": file, "line": line, "column": column, "rule": rule,
            "cwe": "CWE-" + str(cwe) if cwe else None, "severity": severity,
            "message": message, "suggestion": suggestion}


def report(findings=(), threshold="MEDIUM", error=None):
    summary = dict.fromkeys(LEVELS, 0)
    severity_order = {level: index for index, level in enumerate(LEVELS)}
    minimum = severity_order[threshold]
    ordered = sorted(findings, key=lambda row: (
        -severity_order[row["severity"]], row["file"], row["line"],
        row["rule"], row["cwe"] is None, row["column"], row["cwe"] or "", row["message"],
    ))
    seen = set()
    visible = []
    size = 0
    omitted = 0
    for row in ordered:
        dependency = row["message"] if row["rule"].startswith(("CVE-", "GHSA-", "PYSEC-")) else ""
        key = (row["file"], row["line"], row["rule"], dependency)
        if key in seen:
            continue
        seen.add(key)
        summary[row["severity"]] += 1
        if severity_order[row["severity"]] < minimum:
            continue
        row_size = len(json.dumps(row, ensure_ascii=True, separators=(",", ":"))) + 1
        if len(visible) >= 30 or size + row_size > 9000:
            omitted += 1
            continue
        visible.append(row)
        size += row_size
    return {"status": "FAIL" if error or visible or omitted else "PASS",
            "summary": summary, "findings": visible, "truncated": bool(omitted),
            "omitted": omitted, "error": error}
