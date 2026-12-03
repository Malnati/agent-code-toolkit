"""Typed stdio interface and independent verification entrypoint for CI."""
import json
import os
import sys
from pathlib import Path
from tempfile import mkdtemp
from typing import Annotated

from pydantic import Field, StrictBool

from gate import (Gate, Plan, Runner, Receipt, Verdict, ROOT, POLICY,
                  SAST, PYSA, SCA, SECRETS, IAC, validate_snapshot, write_json)

Relative = Annotated[str, Field(strict=True, min_length=1, max_length=512)]
Version = Annotated[str, Field(strict=True, pattern=r"^[A-Za-z0-9_.-]{1,96}$")]
ReportId = Annotated[str, Field(strict=True, pattern=r"^[0-9a-f]{32}$")]
ReportIds = Annotated[list[ReportId], Field(max_length=5)]


def serve(gate: Gate):
    from mcp.server.fastmcp import FastMCP
    mcp = FastMCP("py-deploy-sec-mcp")

    @mcp.tool()
    def scan_python_sast(subpath: Relative, exclude_tests: StrictBool = False) -> Receipt:
        """Run Bandit and Opengrep on the operator-configured Python target."""
        return gate.scan(SAST, subpath, exclude_tests)

    @mcp.tool()
    def run_pysa_taint_audit(subpath: Relative) -> Receipt:
        """Run Pyrefly and Pysa with reviewed models on the configured target."""
        return gate.scan(PYSA, subpath)

    @mcp.tool()
    def audit_python_dependencies(lockfile_path: Relative, generate_sbom: StrictBool = True) -> Receipt:
        """Scan the configured lock against the local DB and optionally emit an SBOM."""
        return gate.scan(SCA, lockfile_path, generate_sbom)

    @mcp.tool()
    def scan_release_secrets(subpath: Relative = ".", scan_git_history: StrictBool = False) -> Receipt:
        """Scan the entire release, plus trusted history when configured."""
        return gate.scan(SECRETS, subpath, scan_git_history)

    @mcp.tool()
    def verify_deploy_iac(iac_path: Relative) -> Receipt:
        """Run offline Checkov checks on the configured deployment files."""
        return gate.scan(IAC, iac_path)

    @mcp.tool()
    def evaluate_release_gate(release_version: Version, reports: ReportIds) -> Verdict:
        """Evaluate required receipts from this session. This does not authorize deployment."""
        return gate.evaluate(release_version, reports)

    mcp.run(transport="stdio")


def main():
    os.umask(0o077)
    args = sys.argv[1:]
    if args not in ([], ["verify"]):
        return 2
    try:
        validate_snapshot(ROOT)
        plan = Plan.load(POLICY / "release.json")
        artifacts = Path(mkdtemp(prefix="run-", dir="/artifacts"))
        gate = Gate(plan, Runner(artifacts))
        if not args:
            serve(gate)
            return 0
        verdict = gate.verify_all()
        write_json(artifacts / "gate.json", {"release_version": plan.release_version, **verdict,
                                            "checks": gate.receipts})
        print(json.dumps({**verdict, "receipt": f"{artifacts.name}/gate.json"}))
        return 0 if verdict["gate_passed"] else 1
    except (OSError, ValueError, TypeError, KeyError, RecursionError):
        if args:
            print('{"verdict":"BLOCK","gate_passed":false,"reason":"setup_failed"}')
        else:
            print("Offline verification setup failed.", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
