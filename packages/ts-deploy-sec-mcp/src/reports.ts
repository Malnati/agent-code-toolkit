export interface Finding {
  ruleId: string;
  blocking: boolean;
  file?: string;
  line?: number;
}
export type Engine = "tsc" | "oxlint" | "eslint" | "opengrep" | "gitleaks" | "osv" |
  "licenses" | "cyclonedx" | "checkov" | "trivy" | "dockle";

export function object(value: unknown): Record<string, unknown> {
  if (!value || typeof value !== "object" || Array.isArray(value)) throw Error("invalid object");
  return value as Record<string, unknown>;
}

export function list(value: unknown): unknown[] {
  if (!Array.isArray(value)) throw Error("invalid list");
  return value;
}

export function requireEvidence(condition: unknown): asserts condition {
  if (!condition) throw Error("missing or inconsistent evidence");
}

function finding(id: unknown, file?: unknown, line?: unknown, blocking = true): Finding {
  return {
    ruleId: typeof id === "string" && /^[A-Za-z0-9_.:/()-]{1,180}$/.test(id) ? id : "diagnostic",
    blocking,
    file: typeof file === "string" && file.length <= 512 ? file : undefined,
    line: typeof line === "number" && Number.isSafeInteger(line) && line > 0 ? line : undefined,
  };
}

export function osvPackages(data: unknown) {
  const rows = list(object(data).results);
  requireEvidence(rows.length === 1);
  return list(object(rows[0]).packages).map(object);
}

export function decode(engine: Engine, code: number, stdout: string): Finding[] {
  if (engine === "tsc") {
    if (code === 0 && !stdout.trim()) return [];
    requireEvidence(code === 1 || code === 2);
    const matches = [...stdout.matchAll(/^(?:(.+)\((\d+),\d+\): )?error (TS\d+):/gm)];
    requireEvidence(matches.length > 0);
    return matches.map(m => finding(m[3], m[1], Number(m[2])));
  }
  const allowed = engine === "gitleaks" ? [0, 23] :
    ["eslint", "oxlint", "opengrep", "osv", "checkov", "dockle"].includes(engine) ? [0, 1] : [0];
  requireEvidence(allowed.includes(code));
  const data: unknown = JSON.parse(stdout);
  let findings: Finding[];
  switch (engine) {
    case "eslint": {
      const files = list(data).map(object);
      requireEvidence(files.length > 0);
      findings = files.flatMap(file => list(file.messages).map(object)
        .map(m => finding(m.ruleId, file.filePath, m.line)));
      break;
    }
    case "oxlint": {
      const result = object(data);
      requireEvidence(typeof result.number_of_files === "number" && result.number_of_files > 0);
      findings = list(result.diagnostics).map(object)
        .map(m => finding(m.code, m.filename));
      break;
    }
    case "opengrep": {
      const result = object(data);
      requireEvidence(list(result.errors).length === 0 && list(object(result.paths).scanned).length > 0);
      findings = list(result.results).map(object)
        .map(m => finding(m.check_id, m.path, object(m.start).line));
      break;
    }
    case "gitleaks":
      findings = list(data === null && code === 0 ? [] : data).map(object).map(m => finding(m.RuleID, m.File, m.StartLine));
      requireEvidence((code === 23) === (findings.length > 0));
      break;
    case "osv":
      findings = osvPackages(data).flatMap(pkg => list(pkg.vulnerabilities ?? []).map(object)
        .map(v => finding(v.id)));
      break;
    case "checkov": {
      const frameworks = Array.isArray(data) ? data.map(object) : [object(data)];
      requireEvidence(frameworks.length > 0);
      findings = frameworks.flatMap(framework => {
        const summary = object(framework.summary);
        const results = object(framework.results);
        requireEvidence(summary.parsing_errors === 0 && summary.skipped === 0);
        const passed = list(results.passed_checks);
        const failed = list(results.failed_checks).map(object);
        requireEvidence(summary.passed === passed.length && summary.failed === failed.length &&
          passed.length + failed.length > 0);
        return failed.map(m => finding(m.check_id, m.file_path));
      });
      break;
    }
    case "trivy": {
      const result = object(data);
      const targets = list(result.Results).map(object);
      requireEvidence(result.SchemaVersion === 2 && targets.length > 0);
      findings = targets.flatMap(target => list(target.Vulnerabilities ?? []).map(object)
        .map(v => finding(v.VulnerabilityID, undefined, undefined,
          !["LOW", "MEDIUM"].includes(String(v.Severity)))));
      break;
    }
    case "dockle": {
      const result = object(data);
      const summary = object(result.summary);
      const details = list(result.details).map(object);
      for (const level of ["fatal", "warn", "info", "pass"]) {
        requireEvidence(Number.isSafeInteger(summary[level]) && Number(summary[level]) >= 0);
      }
      requireEvidence(Number(summary.fatal) + Number(summary.warn) + Number(summary.pass) > 0);
      findings = details.map(d => finding(d.code, undefined, undefined, !["INFO", "SKIP", "PASS"].includes(String(d.level))));
      requireEvidence(findings.filter(f => f.blocking).length === Number(summary.fatal) + Number(summary.warn));
      break;
    }
    case "licenses":
      Object.values(object(data)).forEach(entry => requireEvidence(typeof object(entry).licenses === "string"));
      return [];
    case "cyclonedx": {
      const bom = object(data);
      requireEvidence(bom.bomFormat === "CycloneDX" && bom.specVersion === "1.6" &&
        object(object(bom.metadata).component).type === "application");
      return [];
    }
  }
  requireEvidence(code === 0 || findings.some(f => f.blocking));
  return findings;
}
