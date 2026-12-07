"""Offline release verification. The release supplies data, never commands."""
from __future__ import annotations

import json
import os
import re
import shutil
import signal
import stat
import subprocess
import tempfile
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path, PurePosixPath
from threading import Lock
from typing import Literal, TypedDict
from uuid import uuid4

ROOT = Path("/workspace")
POLICY = Path("/policy")
DB = Path("/opt/offline-dbs/trivy")
BIN = Path("/opt/scanners/bin")
LIMIT = 16 * 1024 * 1024
SAST = "scan_python_sast"
PYSA = "run_pysa_taint_audit"
SCA = "audit_python_dependencies"
LEAK_SCAN = "scan_release_secrets"
IAC = "verify_deploy_iac"
CHECKS = (LEAK_SCAN, SAST, SCA, IAC, PYSA)
REMEDIATION = {
    LEAK_SCAN: "Treat detected credentials as exposed and remove them from the candidate.",
    SAST: "Review blocking Python rules in the audit report.",
    SCA: "Upgrade affected locked packages or review approved exceptions.",
    IAC: "Correct the failing deployment policy checks.",
    PYSA: "Review modeled data flows and correct unsafe sources or sinks.",
}


class ScanResult(TypedDict):
    status: Literal["PASS", "FAIL", "ERROR"]
    engine: str
    blocking_count: int
    rule_sample: list[str]
    artifact: str | None


class Receipt(TypedDict):
    report_id: str | None
    status: Literal["PASS", "BLOCK"]
    engines: list[ScanResult]


class Verdict(TypedDict):
    verdict: Literal["PASS", "BLOCK"]
    gate_passed: bool
    reason: str
    blocked_checks: list[str]
    remediation: list[str]


@dataclass(frozen=True)
class Plan:
    release_version: str
    subpath: str
    lockfile_path: str
    iac_path: str
    production: bool
    exclude_tests: bool
    scan_git_history: bool
    generate_sbom: bool

    @classmethod
    def load(cls, path: Path) -> Plan:
        plan = cls(**json.loads(path.read_bytes()))
        if not re.fullmatch(r"[A-Za-z0-9_.-]{1,96}", plan.release_version):
            raise ValueError("invalid version")
        if any(type(v) is not bool for v in
               (plan.production, plan.exclude_tests, plan.scan_git_history, plan.generate_sbom)):
            raise ValueError("invalid policy flag")
        if not checked_path(ROOT, plan.subpath).is_dir() or not checked_path(ROOT, plan.iac_path).is_dir():
            raise ValueError("expected scan directories")
        lock = checked_path(ROOT, plan.lockfile_path)
        if not lock.is_file() or lock.name not in {"requirements.txt", "poetry.lock", "uv.lock", "Pipfile.lock"}:
            raise ValueError("expected supported lockfile")
        return plan


def checked_path(root: Path, value: str) -> Path:
    if not isinstance(value, str) or not 1 <= len(value) <= 512:
        raise ValueError("invalid path")
    path = PurePosixPath(value)
    if path.is_absolute() or path.as_posix() != value or ".." in path.parts:
        raise ValueError("invalid path")
    target = root
    for part in path.parts:
        if not re.fullmatch(r"[A-Za-z0-9_.][A-Za-z0-9_.-]*", part):
            raise ValueError("invalid segment")
        target /= part
        if target.is_symlink():
            raise ValueError("links rejected")
    if not (target.is_dir() or target.is_file()):
        raise ValueError("missing target")
    return target


def validate_snapshot(root: Path) -> None:
    forbidden = {".git", ".semgrepignore", ".opengrepignore", ".checkov.yml", ".checkov.yaml",
                 ".gitleaksignore", ".gitleaks.toml", ".pyre_configuration", ".pyre_configuration.local",
                 "pyrefly.toml", ".bandit", ".trivyignore", ".trivyignore.yaml"}
    count = 0
    def raise_walk_error(error):
        raise error

    for _, dirs, files, fd in os.fwalk(root, onerror=raise_walk_error):
        for entry in dirs + files:
            count += 1
            info = os.stat(entry, dir_fd=fd, follow_symlinks=False)
            if count > 50000 or entry in forbidden or not (
                stat.S_ISDIR(info.st_mode) or
                (stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and info.st_size < LIMIT)
            ):
                raise ValueError("unsupported snapshot")


def records(value):
    if not isinstance(value, list) or any(not isinstance(x, dict) for x in value):
        raise ValueError("invalid records")
    return value


def high(value):
    if value not in {"UNKNOWN", "LOW", "MEDIUM", "HIGH", "CRITICAL"}:
        raise ValueError("invalid severity")
    return value in {"HIGH", "CRITICAL"}


def findings(engine, doc):
    """Project native records onto rule IDs and policy dispositions only."""
    if engine == "bandit":
        if doc["errors"] != [] or not isinstance(doc["metrics"], dict) or len(doc["metrics"]) <= 1:
            raise ValueError("incomplete Bandit scan")
        return [(x["test_id"], high(x["issue_severity"])) for x in records(doc["results"])]
    if engine == "opengrep":
        if doc["errors"] != [] or not doc["paths"]["scanned"] or doc["paths"].get("skipped"):
            raise ValueError("incomplete Opengrep scan")
        return [(x["check_id"], True) for x in records(doc["results"])]
    if engine == "pyre":
        entries = records(doc)
        if any(type(x["code"]) is not int for x in entries):
            raise ValueError("invalid Pyre codes")
        return [(str(x["code"]), True) for x in entries]
    if engine == "gitleaks":
        return [(x["RuleID"], True) for x in records(doc)]
    if engine == "trivy":
        if doc["SchemaVersion"] != 2:
            raise ValueError("invalid Trivy schema")
        results = records(doc["Results"])
        if not any(x.get("Type") in {"pip", "poetry", "uv", "pipenv"} and
                   records(x.get("Packages") or []) for x in results):
            raise ValueError("no Python package inventory")
        return [(v["VulnerabilityID"], high(v["Severity"])) for x in results
                for v in records(x.get("Vulnerabilities") or [])]
    if engine == "checkov":
        found = []
        coverage = 0
        for report in records(doc if isinstance(doc, list) else [doc]):
            summary = report["summary"]
            result = report["results"]
            for key in ("passed", "failed", "skipped", "parsing_errors"):
                if type(summary[key]) is not int or summary[key] < 0:
                    raise ValueError("invalid Checkov count")
            if summary["parsing_errors"]:
                raise ValueError("incomplete IaC scan")
            for key in ("failed", "skipped"):
                entries = records(result[key + "_checks"])
                if len(entries) != summary[key]:
                    raise ValueError("inconsistent Checkov count")
                found.extend((row["check_id"], True) for row in entries)
            coverage += summary["passed"] + summary["failed"]
        if not coverage:
            raise ValueError("no IaC coverage")
        return found
    raise ValueError("unknown engine")


def launch(argv, *, timeout, **kwargs):
    with subprocess.Popen(argv, start_new_session=True, **kwargs) as proc:
        try:
            return proc.wait(timeout)
        finally:
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass


def write_json(path, doc):
    with path.open("x", encoding="utf-8") as stream:
        json.dump(doc, stream, ensure_ascii=True, separators=(",", ":"))


class Runner:
    def __init__(self, artifacts: Path, execute=launch):
        self.artifacts = artifacts
        self.launch = execute

    def run(self, engine, args, codes=(0,), *, report=False, timeout=180,
            prepare=None, kind="sarif"):
        error = ScanResult(status="ERROR", engine=engine, blocking_count=0, rule_sample=[], artifact=None)
        try:
            with tempfile.TemporaryDirectory() as base:
                tmp = Path(base)
                argv = [str(BIN / engine), *map(str, args)]
                if prepare:
                    argv.extend(map(str, prepare(tmp)))
                output = tmp / "stdout"
                source = tmp / "report.json" if report else output
                if report:
                    argv.extend(["--report-path", str(source)])
                env = {
                    "PATH": f"{BIN}:/usr/bin:/bin", "HOME": base, "TMPDIR": base,
                    "XDG_CONFIG_HOME": base, "XDG_CACHE_HOME": base, "LANG": "C.UTF-8",
                    "PYTHONSAFEPATH": "1", "PYTHONNOUSERSITE": "1",
                    "HTTP_PROXY": "http://127.0.0.1:0", "HTTPS_PROXY": "http://127.0.0.1:0",
                    "ALL_PROXY": "http://127.0.0.1:0", "NO_PROXY": "",
                    "http_proxy": "http://127.0.0.1:0", "https_proxy": "http://127.0.0.1:0",
                    "all_proxy": "http://127.0.0.1:0", "no_proxy": "",
                    "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": "/dev/null",
                    "GIT_NO_REPLACE_OBJECTS": "1", "GIT_TERMINAL_PROMPT": "0",
                    "SYFT_CHECK_FOR_APP_UPDATE": "false", "CHECKOV_SKIP_DOWNLOAD": "true",
                    "SEMGREP_SEND_METRICS": "off", "RUST_LOG": "off",
                }
                diagnostic = tmp / "diagnostic"
                with output.open("wb") as out, diagnostic.open("wb") as err:
                    code = self.launch(argv, shell=False, cwd=tmp, env=env, timeout=timeout,
                                       stdin=subprocess.DEVNULL, stdout=out, stderr=err)
                if diagnostic.stat().st_size >= LIMIT or (engine == "gitleaks" and diagnostic.stat().st_size):
                    return error
                if code not in codes or source.is_symlink() or not source.is_file() or source.stat().st_size >= LIMIT:
                    return error
                if kind == "exitonly":
                    return ScanResult(status="PASS", engine=engine, blocking_count=0, rule_sample=[], artifact=None)
                doc = json.loads(source.read_bytes())
                sample = []
                if kind == "sbom":
                    if doc["bomFormat"] != "CycloneDX" or not records(doc["components"]):
                        return error
                    violations = 0
                    suffix = "cdx.json"
                else:
                    issues = findings(engine, doc)
                    violations = sum(blocking for _, blocking in issues)
                    if code and not issues:
                        return error
                    safe = [{"ruleId": rule, "level": "error" if blocking else "warning",
                             "message": {"text": "Blocking rule violation." if blocking else "Non-blocking finding."}}
                            for rule, blocking in issues
                            if isinstance(rule, str) and re.fullmatch(r"[A-Za-z0-9_.-]{1,160}", rule)]
                    if len(safe) != len(issues):
                        return error
                    # Only rigid, recognized identifier families cross the MCP boundary.
                    sample = sorted({rule for rule, block in issues if block and re.fullmatch(
                        r"(?:B[0-9]{3}|CVE-[0-9]{4}-[0-9]{4,12}|CKV_[A-Z]{1,12}_[0-9]{1,6}|[0-9]{4})", rule
                    )})[:12]
                    doc = {"version": "2.1.0", "runs": [
                        {"tool": {"driver": {"name": engine}}, "results": safe}
                    ]}
                    suffix = "sarif"
                artifact = f"{engine}-{uuid4().hex}.{suffix}"
                write_json(self.artifacts / artifact, doc)
                return ScanResult(status="FAIL" if violations else "PASS", engine=engine,
                                  blocking_count=violations, rule_sample=sample,
                                  artifact=f"{self.artifacts.name}/{artifact}")
        except (OSError, ValueError, TypeError, KeyError, RecursionError, subprocess.SubprocessError):
            return error


class Gate:
    def __init__(self, plan: Plan, runner: Runner):
        self.plan = plan
        self.runner = runner
        self.required = CHECKS if plan.production else CHECKS[:-1]
        self.receipts: dict[str, Receipt] = {}
        self.lock = Lock()

    def record(self, check, engines):
        receipt = Receipt(report_id=uuid4().hex, engines=engines,
                          status="PASS" if engines and all(e["status"] == "PASS" for e in engines) else "BLOCK")
        self.receipts[check] = receipt
        return receipt

    def evaluate(self, release_version, reports) -> Verdict:
        expected = {self.receipts[k]["report_id"] for k in self.required if k in self.receipts}
        valid = (release_version == self.plan.release_version and len(reports) == len(self.required)
                 and len(expected) == len(self.required) and set(reports) == expected)
        blocked = [k for k in self.required if self.receipts.get(k, {}).get("status") != "PASS"]
        passed = valid and not blocked
        return Verdict(verdict="PASS" if passed else "BLOCK", gate_passed=passed,
                       reason="all_passed" if passed else "checks_failed" if valid else "invalid_receipts",
                       blocked_checks=blocked, remediation=[REMEDIATION[k] for k in blocked])

    def defaults(self, check):
        rich = {
            SAST: (self.plan.subpath, self.plan.exclude_tests),
            PYSA: (self.plan.subpath,),
            SCA: (self.plan.lockfile_path, self.plan.generate_sbom),
            LEAK_SCAN: (".", self.plan.scan_git_history),
            IAC: (self.plan.iac_path,),
        }
        return rich[check]

    def scan(self, check, *args) -> Receipt:
        if check not in CHECKS or args != self.defaults(check):
            return Receipt(report_id=None, status="BLOCK", engines=[])
        with self.lock:
            if check not in self.receipts:
                try:
                    engines = self.engines(check)
                except (OSError, ValueError, TypeError, KeyError, RecursionError):
                    engines = [ScanResult(status="ERROR", engine="preflight", blocking_count=0,
                                          rule_sample=[], artifact=None)]
                return self.record(check, engines)
            return self.receipts[check]

    def verify_all(self):
        ids = [self.scan(k, *self.defaults(k))["report_id"] for k in self.required]
        return self.evaluate(self.plan.release_version, ids)

    def engines(self, check):
        run = self.runner.run
        if check == SAST:
            target = checked_path(ROOT, self.plan.subpath)
            bandit_excludes = ["-x", "tests,test"] if self.plan.exclude_tests else []
            opengrep_excludes = ["--exclude", "tests", "--exclude", "test"] if self.plan.exclude_tests else []
            return [
                run("bandit", ["-r", target, "-c", POLICY / "bandit.yaml", "--ignore-nosec",
                               "-f", "json", *bandit_excludes], (0, 1)),
                run("opengrep", ["scan", "--config", POLICY / "opengrep-mit", "--taint-intrafile",
                                 "--strict", "--json", "--metrics=off", "--disable-version-check",
                                 "--disable-nosem", "--no-git-ignore", *opengrep_excludes, target]),
            ]
        if check == PYSA:
            target = checked_path(ROOT, self.plan.subpath)
            models = POLICY / "pysa"
            if not any(target.rglob("*.py")) or not (models / "taint.config").is_file() or not any(models.glob("*.pysa")):
                raise ValueError("missing trusted models")
            def pysa_config(tmp):
                write_json(tmp / ".pyre_configuration", {
                    "source_directories": [str(target)], "taint_models_path": [str(models)],
                })
                return ["analyze"]
            return [
                run("pyrefly", ["check", "--config", POLICY / "pyrefly.toml",
                                "--python-interpreter-path", BIN / "python", target],
                    timeout=240, kind="exitonly"),
                run("pyre", ["--noninteractive", "--output=json"], (0, 1),
                    timeout=600, prepare=pysa_config),
            ]
        if check == SCA:
            return self.dependencies()
        if check == LEAK_SCAN:
            flags = ["--config", POLICY / "gitleaks.toml", "--ignore-gitleaks-allow",
                     "--gitleaks-ignore-path", "/dev/null", "--redact=100", "--no-banner", "--log-level", "error",
                     "--report-format", "json", "--exit-code", "17"]
            engines = [run("gitleaks", ["dir", ROOT, *flags], (0, 17), report=True)]
            if self.plan.scan_git_history:
                history = POLICY / "trusted-history.git"
                if not (history / "HEAD").is_file():
                    raise ValueError("trusted history unavailable")
                engines.append(run("gitleaks", ["git", history, "--log-opts=--all --no-ext-diff --no-textconv",
                                                *flags], (0, 17), report=True))
            return engines
        if check == IAC:
            return [run("checkov", ["--directory", checked_path(ROOT, self.plan.iac_path),
                                    "--config-file", POLICY / "checkov.yaml",
                                    "--skip-download", "--download-external-modules", "false",
                                    "--output", "json", "--quiet", "--compact"], (0, 1))]
        raise ValueError("unknown check")

    def dependencies(self):
        meta = json.loads((DB / "db/metadata.json").read_bytes())
        age = datetime.now(timezone.utc) - datetime.fromisoformat(meta["UpdatedAt"].replace("Z", "+00:00"))
        if meta["Version"] != 2 or not timedelta(0) <= age <= timedelta(days=3):
            raise ValueError("incompatible or stale vulnerability database")
        lock = checked_path(ROOT, self.plan.lockfile_path)
        if lock.name == "requirements.txt":
            for line in lock.read_text().splitlines():
                entry = line.split("#", 1)[0].strip()
                if entry and not re.fullmatch(r"[A-Za-z0-9_.-]+==[A-Za-z0-9_.!+-]+", entry):
                    raise ValueError("requirements must use a flattened exact lock")
        def staged(tmp):
            folder = tmp / "input"
            folder.mkdir()
            shutil.copyfile(lock, folder / lock.name)
            if lock.name == "poetry.lock":
                manifest = checked_path(ROOT, (lock.parent / "pyproject.toml").relative_to(ROOT).as_posix())
                shutil.copyfile(manifest, folder / manifest.name)
            return folder
        vex = POLICY / "release.openvex.json"
        flags = ["--vex", vex] if vex.is_file() else []
        reports = [self.runner.run("trivy", [
            "--config", POLICY / "trivy.yaml", "--cache-dir", DB, "fs", "--offline-scan",
            "--skip-db-update", "--skip-java-db-update", "--skip-check-update",
            "--skip-version-check", "--disable-telemetry", "--cache-backend", "memory",
            "--scanners", "vuln", "--include-dev-deps", "--list-all-pkgs", "--ignorefile", "/dev/null",
            "--format", "json", *flags,
        ], prepare=lambda tmp: [staged(tmp)], timeout=240)]
        if self.plan.generate_sbom:
            reports.append(self.runner.run("syft", ["-o", "cyclonedx-json", "--config", POLICY / "syft.yaml"],
                                           prepare=lambda tmp: [f"dir:{staged(tmp)}"],
                                           kind="sbom", timeout=240))
        return reports
