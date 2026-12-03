import {lstatSync, realpathSync} from "node:fs";
import {join} from "node:path";
import type {Engine, Finding} from "./reports.ts";

export const checks = [
  "verify_ts_types_and_lint", "scan_ts_sast_taint", "scan_release_secrets",
  "audit_ts_supply_chain", "verify_deploy_iac_and_image",
] as const;
export type Check = typeof checks[number];
export const evaluate = "evaluate_deployment_gate";
export const tools = [...checks, evaluate] as const;

export function safePath(root: string, relative: string, kind: "directory" | "file") {
  let target = realpathSync(root);
  if (relative !== ".") {
    for (const part of relative.split("/")) {
      if (!/^[A-Za-z0-9_.@][A-Za-z0-9_.@-]{0,254}$/.test(part) || part === "." || part === "..") {
        throw Error("invalid relative path");
      }
      target = join(target, part);
      if (lstatSync(target).isSymbolicLink()) throw Error("symlink not allowed");
    }
  }
  const stat = lstatSync(target);
  if (kind === "file" ? !stat.isFile() : !stat.isDirectory()) throw Error("invalid path kind");
  return target;
}

export function report(engine: Engine, findings: Finding[]) {
  const blocked = findings.filter(f => f.blocking);
  return {
    summary: {
      engine, findings: findings.length, blocking: blocked.length,
      gate_passed: blocked.length === 0, details_in_artifact: findings.length > 0,
    },
    sarif: {
      version: "2.1.0",
      $schema: "https://json.schemastore.org/sarif-2.1.0.json",
      runs: [{
        tool: {driver: {name: engine}},
        results: findings.map(f => {
          const file = f.file?.replace(/^\/workspace\//, "").replace(/^\.\//, "");
          const uri = file && !file.startsWith("/") && !file.split("/").includes("..")
            ? file.split("/").map(encodeURIComponent).join("/") : undefined;
          return {
            ruleId: f.ruleId, level: f.blocking ? "error" : "note",
            message: {text: "Diagnostic reported by the offline scanner."},
            ...(uri ? {locations: [{physicalLocation: {
              artifactLocation: {uri}, ...(f.line ? {region: {startLine: f.line}} : {}),
            }}]} : {}),
          };
        }),
      }],
    },
  };
}

export class DeploymentGate {
  readonly run: (check: Check, signal?: AbortSignal) => Promise<boolean | {gate_passed: boolean; engines: ReturnType<typeof report>["summary"][]}>;
  #busy = false;
  constructor(run: DeploymentGate["run"]) { this.run = run; }

  async call(name: string, args: unknown, signal?: AbortSignal) {
    if (!args || typeof args !== "object" || Array.isArray(args) || Object.keys(args).length !== 0 ||
      !(tools as readonly string[]).includes(name) || this.#busy) {
      return {gate_passed: false, status: "rejected"} as const;
    }
    this.#busy = true;
    try {
      const selected = name === evaluate ? checks : [name as Check];
      const results = [];
      for (const check of selected) {
        let state = "incomplete";
        let engines: ReturnType<typeof report>["summary"][] | undefined;
        try {
          signal?.throwIfAborted();
          const result = await this.run(check, signal);
          engines = typeof result === "boolean" ? undefined : result.engines;
          state = (typeof result === "boolean" ? result : result.gate_passed) ? "pass" : "block";
        } catch { /* Do not return candidate-controlled diagnostics or host paths. */ }
        results.push({check, state, ...(engines ? {engines} : {})});
      }
      const gate_passed = results.every(r => r.state === "pass") && !signal?.aborted;
      return {gate_passed, status: gate_passed ? "pass" : "block", checks: results} as const;
    } finally { this.#busy = false; }
  }
}
