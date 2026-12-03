import {test} from "node:test";
import assert from "node:assert/strict";
import {mkdtempSync, mkdirSync, realpathSync, symlinkSync, rmSync} from "node:fs";
import {tmpdir} from "node:os";
import {join} from "node:path";
import {safePath, report, DeploymentGate, checks} from "../src/gate.ts";
import {decode} from "../src/reports.ts";

test("canonical paths reject traversal, absolute targets and symlinks", () => {
  const root = mkdtempSync(join(tmpdir(), "sec-test-"));
  try {
    mkdirSync(join(root, "src"));
    symlinkSync("/tmp", join(root, "link"));
    assert.equal(safePath(root, "src", "directory"), join(realpathSync(root), "src"));
    for (const name of ["../tmp", "/tmp", "link", "src/../src", "-flag", "missing"]) {
      assert.throws(() => safePath(root, name, "directory"));
    }
  } finally { rmSync(root, {recursive: true, force: true}); }
});

test("SARIF retains every finding but not raw scanner strings in the MCP response", () => {
  const items = Array.from({length: 100}, (_, i) => ({ruleId: "RULE", file: "DO_NOT_ECHO", line: i+1, blocking: true}));
  const {summary, sarif} = report("opengrep", items);
  assert.equal(sarif.runs[0].results.length, 100);
  assert.equal(summary.findings, 100);
  assert.equal(JSON.stringify(summary).includes("DO_NOT_ECHO"), false);
});

test("gate runs all checks itself and refuses caller reports or failed evidence", async () => {
  const passing = new DeploymentGate(async () => true);
  assert.equal((await passing.call("evaluate_deployment_gate", {})).gate_passed, true);
  for (const args of [{reports: checks}, {release_version: "other"}]) {
    assert.equal((await passing.call("evaluate_deployment_gate", args)).gate_passed, false);
  }
  const seen: string[] = [];
  const blocked = new DeploymentGate(async name => {
    seen.push(name);
    if (name === checks[0]) throw new Error("private scanner error");
    return true;
  });
  const result = await blocked.call("evaluate_deployment_gate", {});
  assert.deepEqual(seen, [...checks]);
  assert.equal(result.gate_passed, false);
  assert.doesNotMatch(JSON.stringify(result), /private scanner error/);
});

test("parser blocks malformed, incomplete and erased scanner reports", () => {
  assert.deepEqual(decode("eslint", 0, '[{"messages":[],"filePath":"/workspace/f.ts"}]'), []);
  assert.throws(() => decode("eslint", 0, "[]"));
  assert.throws(() => decode("opengrep", 0, '{"results":[],"errors":[{}],"paths":{"scanned":["file.ts"]}}'));
  assert.throws(() => decode("gitleaks", 42, "[]"));
  assert.throws(() => decode("trivy", 0, '{"SchemaVersion":2,"Results":[]}'));
});

test("license evidence requires installed packages and blocks unknown expressions", async () => {
  const {auditLicenses, freshDatabase} = await import("../src/scanners.ts");
  const osv = {results: [{packages: [{package: {name: "dep", version: "1.0.0"}}]}]};
  const root = {"app@1.0.0": {licenses: "MIT"}};
  assert.deepEqual(auditLicenses(osv, {...root, "dep@1.0.0": {licenses: "Apache-2.0"}}, "app@1.0.0"), []);
  assert.equal(auditLicenses(osv, {...root, "dep@1.0.0": {licenses: "(MIT OR GPL-3.0)"}}, "app@1.0.0")[0].blocking, true);
  assert.throws(() => auditLicenses(osv, root, "app@1.0.0"));
  assert.throws(() => auditLicenses({results: []}, root, "app@1.0.0"));
  const now = Date.parse("2026-01-10T00:00:00Z");
  freshDatabase("2026-01-09T00:00:00Z", now);
  for (const date of ["2026-01-02T00:00:00Z", "2026-01-11T00:00:00Z", "invalid"]) {
    assert.throws(() => freshDatabase(date, now));
  }
});

test("image severity, secret scanner exit codes and suppression remain deterministic", () => {
  const image = (Severity: string) => JSON.stringify({
    SchemaVersion: 2, Results: [{Vulnerabilities: [{VulnerabilityID: "CVE-2026-1000", Severity}]}],
  });
  assert.equal(decode("trivy", 0, image("MEDIUM"))[0].blocking, false);
  for (const level of ["HIGH", "CRITICAL", "UNKNOWN"]) {
    assert.equal(decode("trivy", 0, image(level))[0].blocking, true);
  }
  assert.equal(decode("gitleaks", 23, '[{"RuleID":"synthetic","Secret":"do-not-retain"}]')[0].blocking, true);
  assert.throws(() => decode("gitleaks", 0, '[{"RuleID":"unexpected"}]'));
  const checkov = {summary: {passed: 1, failed: 0, skipped: 0, parsing_errors: 0},
    results: {passed_checks: [{}], failed_checks: []}};
  assert.deepEqual(decode("checkov", 0, JSON.stringify(checkov)), []);
  for (const key of ["parsing_errors", "skipped"]) {
    assert.throws(() => decode("checkov", 0, JSON.stringify({...checkov, summary: {...checkov.summary, [key]: 1}})));
  }
});
