"""Typed stdio interface and independent verification entrypoint for CI."""
import json
import os
import sys
from pathlib import Path
from tempfile import mkdtemp
from typing import Annotated

from pydantic import Field, StrictBool

from gate import (Gate, Plan, Runner, Receipt, Verdict, ROOT, POLICY,
                  SAST, PYSA, SCA, LEAK_SCAN, IAC, validate_snapshot, write_json)

Relative = Annotated[str, Field(strict=True, min_length=1, max_length=512)]
Version = Annotated[str, Field(strict=True, pattern=r"^[A-Za-z0-9_.-]{1,96}$")]
ReportId = Annotated[str, Field(strict=True, pattern=r"^[0-9a-f]{32}$")]
ReportIds = Annotated[list[ReportId], Field(max_length=5)]


def serve(gate: Gate):
    from mcp.server.fastmcp import FastMCP
    from mcp.server.fastmcp.exceptions import ToolError
    from mcp.types import TextContent

    class ReleaseMCP(FastMCP):
        async def call_tool(self, name, arguments):
            try:
                content, result = await super().call_tool(name, arguments)
            except ToolError:
                raise ToolError("[ERRO] Chamada MCP recusada. Próximo passo: confira os tipos e use apenas os parâmetros previstos no plano aprovado.") from None
            if result.get("verdict", result.get("status")) == "PASS":
                message = "[LOG] Verificação concluída. Próximo passo: reúna os recibos requeridos ou confirme o gate independente no CI."
            elif result.get("report_id", "") is None:
                message = "[ERRO] Entrada fora do plano aprovado. Próximo passo: repita com os parâmetros do plano, sem alterar seu escopo."
            elif result.get("reason") == "invalid_receipts":
                message = "[AVISO] Recibos não conferem com a sessão. Próximo passo: reúna os IDs das verificações obrigatórias desta sessão e repita."
            else:
                message = "[ERRO] Verificação bloqueada. Próximo passo: corrija as verificações indicadas no recibo antes de repetir."
            return [*content, TextContent(type="text", text=message)], result

    mcp = ReleaseMCP("py-deploy-sec-mcp")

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
        return gate.scan(LEAK_SCAN, subpath, scan_git_history)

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
        print("[ERRO] Modo inválido. Próximo passo: use verify para a verificação independente, ou inicie sem argumentos para MCP.", file=sys.stderr)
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
        print("[LOG] Gate avaliado. Próximo passo: confira o recibo antes de promover."
              if verdict["gate_passed"] else
              "[ERRO] Gate bloqueado. Próximo passo: aplique as correções indicadas no recibo e reexecute no CI.",
              file=sys.stderr)
        return 0 if verdict["gate_passed"] else 1
    except (OSError, ValueError, TypeError, KeyError, RecursionError):
        if args:
            print('{"verdict":"BLOCK","gate_passed":false,"reason":"setup_failed"}')
        print("[ERRO] Preparação offline falhou. Próximo passo: confira o snapshot, o plano e o diretório de artefatos.", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
