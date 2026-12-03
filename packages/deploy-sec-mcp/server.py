"""Stdio MCP adapter and non-agent promotion gate."""
import argparse
import json
import os
import resource
import sys
from pathlib import Path
from typing import Annotated, Any

from mcp.server.fastmcp import FastMCP
from pydantic import Field

from verifier import CHECKS, LIMIT, POLICIES, Release

ReleaseId = Annotated[str, Field(strict=True, pattern=r"^[A-Za-z0-9_.-]{1,96}$")]
ReportId = Annotated[str, Field(strict=True, pattern=r"^[a-f0-9]{32}$")]
ReportIds = Annotated[list[ReportId], Field(max_length=len(CHECKS))]


def make_server(release):
    mcp = FastMCP("deploy-security-verifier")

    @mcp.tool()
    def lint_container_definitions() -> dict[str, Any]:
        """Lint all build and service definitions in the approved release plan."""
        return release.verify(CHECKS[0])

    @mcp.tool()
    def validate_podman_quadlets() -> dict[str, Any]:
        """Generate and verify all planned Quadlet units without starting them."""
        return release.verify(CHECKS[1])

    @mcp.tool()
    def scan_release_secrets() -> dict[str, Any]:
        """Scan the entire snapshot and, if required by policy, trusted Git history."""
        return release.verify(CHECKS[2])

    @mcp.tool()
    def audit_candidate_image() -> dict[str, Any]:
        """Audit the planned local image archive and produce its SBOM."""
        return release.verify(CHECKS[3])

    @mcp.tool()
    def verify_iac_and_scripts() -> dict[str, Any]:
        """Check scripts and infrastructure in the approved release scope."""
        return release.verify(CHECKS[4])

    @mcp.tool()
    def evaluate_deployment_gate(release_id: ReleaseId, reports: ReportIds) -> dict[str, Any]:
        """Evaluate receipts issued in this session for this release only."""
        return release.gate.evaluate(release_id, reports)

    return mcp


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--gate", action="store_true", help="Run every check without an agent")
    args = parser.parse_args()
    os.umask(0o077)
    resource.setrlimit(resource.RLIMIT_FSIZE, (LIMIT, LIMIT))
    try:
        artifacts = Path("/audit")
        if any(artifacts.iterdir()):
            raise ValueError("audit directory must be empty")
        plan_path = POLICIES / "release.json"
        with plan_path.open("rb") as plan_file:
            raw_plan = plan_file.read(65_537)
        if len(raw_plan) > 65_536:
            raise ValueError("release plan too large")
        plan = json.loads(raw_plan)
        release = Release(plan, Path("/tmp"), artifacts)
        if args.gate:
            results = [release.verify(check) for check in CHECKS]
            verdict = release.gate.evaluate(plan["release_id"], [r["report_id"] for r in results])
            payload = {"release_id": plan["release_id"], "image_tar_sha256": plan["image_tar_sha256"],
                       **verdict, "reports": results}
            with (artifacts / "gate.json").open("x") as out:
                json.dump(payload, out)
            print(json.dumps(verdict))
            return 0 if verdict["verdict"] == "PASS" else 1
    except (OSError, TypeError, ValueError, RecursionError):
        print("Release verification could not start or save evidence.", file=sys.stderr)
        return 2
    make_server(release).run(transport="stdio")
    return 0


if __name__ == "__main__":
    sys.exit(main())
