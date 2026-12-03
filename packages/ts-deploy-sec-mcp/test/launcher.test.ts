import {test} from "node:test";
import assert from "node:assert/strict";
import {spawnSync} from "node:child_process";
import {mkdirSync, mkdtempSync, rmSync, writeFileSync} from "node:fs";
import {join} from "node:path";
import {tmpdir} from "node:os";

test("launcher pins an offline non-root container and rejects overlapping mounts and tags", () => {
  const root = mkdtempSync(join(tmpdir(), "ts-sec-launch-"));
  try {
    const dirs = Object.fromEntries(["RELEASE_DIR", "TS_SEC_POLICY", "OFFLINE_VULN_DBS", "PIPELINE_ARTIFACTS"]
      .map(key => {const dir = join(root, key); mkdirSync(dir); return [key, dir];}));
    writeFileSync(join(root, "podman"), '#!/bin/sh\n[ "$1" = info ] && exit 0\nprintf "%s\\n" "$@"\n', {mode: 0o700});
    const env = {...dirs, PATH: `${root}:${process.env.PATH}`,
      TS_SEC_IMAGE: `example.internal/ts-deploy-sec-mcp@sha256:${"a".repeat(64)}`};
    const launch = (overrides = {}) => spawnSync("./run-isolated", ["--ci"], {
      env: {...env, ...overrides}, encoding: "utf8",
    });
    const success = launch();
    assert.equal(success.status, 0);
    for (const flag of ["--network=none", "--read-only", "--cap-drop=ALL", "--user=10001:10001", "--pull=never", "--ci"]) {
      assert.ok(success.stdout.split("\n").includes(flag));
    }
    assert.equal(launch({TS_SEC_IMAGE: "example.internal/scan:latest"}).status, 2);
    assert.equal(launch({PIPELINE_ARTIFACTS: dirs.RELEASE_DIR}).status, 2);
    assert.equal(launch({TS_SEC_POLICY: join(root, "missing")}).status, 2);
  } finally { rmSync(root, {recursive: true, force: true}); }
});
