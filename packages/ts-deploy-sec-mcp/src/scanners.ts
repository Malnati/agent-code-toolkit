import {execFile} from "node:child_process";
import {createHash, randomUUID} from "node:crypto";
import {createReadStream, existsSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync} from "node:fs";
import {basename, dirname, join} from "node:path";
import {promisify} from "node:util";
import {report, safePath, type Check} from "./gate.ts";
import {decode, object, osvPackages, requireEvidence, type Engine} from "./reports.ts";

const exec = promisify(execFile);
const workspace = "/workspace";
const policy = "/policy";
const builtin = "/opt/ts-deploy-sec-mcp/policy";
const db = "/opt/offline-dbs";
const maxOutput = 16 * 1024 * 1024;
const env = {
  PATH: "/opt/tools/bin:/usr/local/bin:/usr/bin:/bin",
  HOME: "/tmp", TMPDIR: "/tmp", XDG_CACHE_HOME: "/tmp", CI: "true", NO_COLOR: "1",
  NO_PROXY: "*", HTTP_PROXY: "http://127.0.0.1:0", HTTPS_PROXY: "http://127.0.0.1:0",
  ALL_PROXY: "http://127.0.0.1:0", SEMGREP_SEND_METRICS: "off", SEMGREP_ENABLE_VERSION_CHECK: "0",
  OPENGREP_SEND_METRICS: "off", OPENGREP_ENABLE_VERSION_CHECK: "0",
  GIT_CONFIG_NOSYSTEM: "1", GIT_CONFIG_GLOBAL: "/dev/null", GIT_TERMINAL_PROMPT: "0",
  OSV_SCANNER_LOCAL_DB_CACHE_DIRECTORY: join(db, "osv"),
  NPM_CONFIG_USERCONFIG: "/dev/null", NPM_CONFIG_GLOBALCONFIG: "/dev/null",
  NPM_CONFIG_OFFLINE: "true", NPM_CONFIG_IGNORE_SCRIPTS: "true",
  CKV_SKIP_UPDATE: "true", LOG_LEVEL: "ERROR",
};
const names = {
  tsc: "tsc", eslint: "eslint", oxlint: "oxlint", opengrep: "opengrep", gitleaks: "gitleaks",
  osv: "osv-scanner", licenses: "license-checker-rseidelsohn", cyclonedx: "cyclonedx-npm",
  checkov: "checkov", trivy: "trivy", dockle: "dockle",
} satisfies Record<Engine, string>;
const licenses = new Set(["MIT", "Apache-2.0", "BSD-2-Clause", "BSD-3-Clause", "ISC", "MPL-2.0"]);

function readJson(path: string): unknown {
  return JSON.parse(readFileSync(path, "utf8"));
}

export function freshDatabase(value: unknown, now = Date.now()) {
  requireEvidence(typeof value === "string" && /^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$/.test(value));
  const timestamp = Date.parse(value);
  requireEvidence(Number.isFinite(timestamp) && timestamp <= now && now - timestamp <= 7 * 86_400_000);
}

export function loadPlan() {
  const plan = object(readJson(safePath(policy, "release.json", "file")));
  const {release_digest, image_sha256, subpath, tsconfig_path, lockfile_path, iac_path,
    image_tar_path, scan_git_history, generate_sbom} = plan;
  requireEvidence(typeof release_digest === "string" && /^sha256:[a-f0-9]{64}$/.test(release_digest));
  requireEvidence(typeof image_sha256 === "string" && /^[a-f0-9]{64}$/.test(image_sha256));
  requireEvidence(typeof scan_git_history === "boolean" && typeof generate_sbom === "boolean");
  requireEvidence(typeof subpath === "string" && typeof tsconfig_path === "string" &&
    typeof lockfile_path === "string" && typeof iac_path === "string" && typeof image_tar_path === "string");
  const source = safePath(workspace, subpath, "directory");
  const tsconfig = safePath(source, tsconfig_path, "file");
  const lockfile = safePath(source, lockfile_path, "file");
  requireEvidence(dirname(lockfile) === source && ["package-lock.json", "pnpm-lock.yaml"].includes(basename(lockfile)));
  requireEvidence(!existsSync(join(workspace, ".git")) && !existsSync(join(source, ".npmrc")));
  return {
    release_digest, image_sha256, source, tsconfig, lockfile, scan_git_history, generate_sbom,
    iac: safePath(workspace, iac_path, "directory"), image: safePath(workspace, image_tar_path, "file"),
  };
}

async function sha256(path: string, signal?: AbortSignal) {
  const hash = createHash("sha256");
  for await (const chunk of createReadStream(path, {signal})) hash.update(chunk);
  return hash.digest("hex");
}

async function run(engine: Engine, args: string[], cwd: string, signal?: AbortSignal) {
  try {
    const output = await exec(join("/opt/tools/bin", names[engine]), args, {
      shell: false, cwd, env, timeout: 120_000, killSignal: "SIGKILL",
      maxBuffer: maxOutput, signal,
    });
    return {code: 0, stdout: output.stdout};
  } catch (error) {
    const failure = object(error);
    if (typeof failure.code !== "number" || typeof failure.stdout !== "string" || signal?.aborted) {
      throw Error("scanner execution incomplete");
    }
    return {code: failure.code, stdout: failure.stdout};
  }
}

const put = (file: string, data: unknown) => writeFileSync(file, JSON.stringify(data), {mode: 0o600, flag: "wx"});

export function auditLicenses(inventory: unknown, rawLicenses: unknown, rootPackage: string) {
  const records = object(rawLicenses);
  const expected = new Set(osvPackages(inventory).map(row => {
    const pkg = object(row.package);
    requireEvidence(typeof pkg.name === "string" && typeof pkg.version === "string" && pkg.version.length > 0);
    return `${pkg.name}@${pkg.version}`;
  }));
  requireEvidence(expected.size > 0 && Object.hasOwn(records, rootPackage));
  for (const name of expected) requireEvidence(Object.hasOwn(records, name));
  return [...new Set([...expected, ...Object.keys(records)])].flatMap(name => {
    const license = object(records[name]).licenses;
    return typeof license === "string" && licenses.has(license) ? [] : [{ruleId: "license-not-allowed", blocking: true}];
  });
}

export function scannerSession(plan: ReturnType<typeof loadPlan>) {
  const id = randomUUID();
  const out = join("/artifacts", id);
  mkdirSync(out, {mode: 0o700});
  const sarifRuns: ReturnType<typeof report>["sarif"]["runs"] = [];
  return {
    id,
    finish(result: {gate_passed: boolean; status: string}) {
      // Both are written before the receipt. CI uses stdout plus container exit status, never files
      // from a session accessible to the advisory MCP client.
      put(join(out, "gate.sarif"), {version: "2.1.0", runs: sarifRuns});
      const rows = sarifRuns.map(r => `<tr><td>${r.tool.driver.name}</td><td>${r.results.length}</td></tr>`).join("");
      writeFileSync(join(out, "gate.html"),
        `<!doctype html><html lang="pt-BR"><meta charset="utf-8"><title>Verificação da versão</title><h1>${result.gate_passed ? "Versão aprovada" : "Versão bloqueada"}</h1><p>${result.gate_passed ? "LOG — Próximo passo: confirme a verificação independente antes de publicar a versão." : "ERRO — Próximo passo: revise os achados e corrija a versão antes de verificar novamente."}</p><table><thead><tr><th>Verificação</th><th>Achados</th></tr></thead><tbody>${rows}</tbody></table></html>`,
        {flag: "wx", mode: 0o600});
      const receipt = {...result, release_digest: plan.release_digest, artifact_id: id};
      put(join(out, "gate.json"), receipt);
      return receipt;
    },
    async inspect(check: Check, signal?: AbortSignal) {
      const summaries: ReturnType<typeof report>["summary"][] = [];
      const save = (engine: Engine, findings: Parameters<typeof report>[1], suffix = "") => {
        const {sarif, summary} = report(engine, findings);
        put(join(out, `${check}-${engine}${suffix}.sarif`), sarif);
        sarifRuns.push(...sarif.runs);
        summaries.push(summary);
      };
      const execute = async (engine: Engine, args: string[], cwd = plan.source, suffix = "") => {
        const {code, stdout} = await run(engine, args, cwd, signal);
        const findings = decode(engine, code, stdout);
        save(engine, findings, suffix);
        return stdout;
      };
      switch (check) {
        case "verify_ts_types_and_lint":
          await execute("tsc", ["--noEmit", "--strict", "--noCheck", "false", "--incremental", "false",
            "--composite", "false", "--pretty", "false", "--project", plan.tsconfig]);
          await execute("oxlint", ["--type-aware", "--disable-nested-config", "--no-ignore", "-c",
            join(builtin, "oxlint.json"), "--format", "json", plan.source]);
          await execute("eslint", ["--no-config-lookup", "--no-inline-config", "--no-ignore", "--config",
            join("/opt/tools", "eslint.security.config.mjs"), "--format", "json", plan.source]);
          break;
        case "scan_ts_sast_taint":
          await execute("opengrep", ["scan", "--taint-intrafile", "--strict", "--error", "--json",
            "--metrics=off", "--disable-nosem", "--no-git-ignore", "--x-ignore-semgrepignore-files",
            "--config", safePath(policy, "opengrep", "directory"), plan.source]);
          break;
        case "scan_release_secrets": {
          // Secret scanner output is never persisted, including nominally redacted logs and matches.
          const options = ["--config", join(builtin, "gitleaks.toml"), "--gitleaks-ignore-path",
            join(builtin, "empty.ignore"), "--ignore-gitleaks-allow", "--redact=100",
            "--report-format", "json", "--report-path", "-", "--exit-code", "23"];
          await execute("gitleaks", ["dir", ...options, workspace]);
          if (plan.scan_git_history) {
            const history = safePath(policy, "git-history", "directory");
            safePath(history, "HEAD", "file");
            requireEvidence(!existsSync(join(history, "shallow")) &&
              !existsSync(join(history, "objects", "info", "alternates")));
            await execute("gitleaks", ["git", ...options, "--log-opts=--all", history], "/tmp", "-history");
          }
          break;
        }
        case "audit_ts_supply_chain": {
          const metadata = object(readJson(safePath(db, "freshness.json", "file")));
          freshDatabase(metadata.osv);
          safePath(db, "osv/osv-scalibr/npm/all.zip", "file");
          const osv = await execute("osv", ["scan", "source", "--offline", "--all-packages",
            "--config", join(builtin, "osv.toml"), "--lockfile", plan.lockfile, "--format", "json"]);
          const library = object(readJson(safePath(plan.source, "package.json", "file")));
          requireEvidence(typeof library.name === "string" && typeof library.version === "string");
          const inventory = await run("licenses", ["--start", plan.source, "--json"], plan.source, signal);
          requireEvidence(inventory.code === 0);
          save("licenses", auditLicenses(JSON.parse(osv), JSON.parse(inventory.stdout), `${library.name}@${library.version}`));
          if (plan.generate_sbom) {
            requireEvidence(basename(plan.lockfile) === "package-lock.json");
            const bom = await execute("cyclonedx", ["--package-lock-only", "--spec-version", "1.6",
              "--output-format", "JSON", "--output-file", "-", join(plan.source, "package.json")]);
            put(join(out, "sbom.cdx.json"), JSON.parse(bom));
          }
          break;
        }
        case "verify_deploy_iac_and_image": {
          await execute("checkov", ["--directory", plan.iac, "--config-file", join(builtin, "checkov.yaml"),
            "--skip-download", "--download-external-modules", "false", "--output", "json"], "/tmp");
          requireEvidence(await sha256(plan.image, signal) === plan.image_sha256);
          const metadata = object(readJson(safePath(db, "freshness.json", "file")));
          freshDatabase(metadata.trivy);
          safePath(db, "trivy/db/trivy.db", "file");
          const cache = mkdtempSync("/tmp/trivy-");
          try {
            // Trivy needs writable scratch for its scan cache; the mirrors stay read-only.
            mkdirSync(join(cache, "db"));
            for (const file of ["trivy.db", "metadata.json"]) {
              const source = safePath(db, `trivy/db/${file}`, "file");
              // Symlink only the known trusted database files; no candidate paths.
              const {symlinkSync} = await import("node:fs");
              symlinkSync(source, join(cache, "db", file));
            }
            await execute("trivy", ["--cache-dir", cache, "--config", join(builtin, "trivy.yaml"),
              "image", "--input", plan.image, "--offline-scan", "--skip-db-update",
              "--skip-java-db-update", "--skip-check-update", "--disable-telemetry", "--skip-version-check",
              "--scanners", "vuln", "--ignorefile", join(builtin, "empty.ignore"),
              "--pkg-types", "os,library", "--format", "json"], "/tmp");
            await execute("dockle", ["--input", plan.image, "--exit-code", "1", "--exit-level", "warn",
              "--format", "json"], "/tmp");
          } finally { rmSync(cache, {recursive: true, force: true}); }
          break;
        }
      }
      return {gate_passed: summaries.every(s => s.gate_passed), engines: summaries};
    },
  };
}
