"""Deterministic verification core. No MCP or transport dependency."""
import hashlib
import json
import os
import re
import signal
import stat
import subprocess
import tarfile
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path, PurePosixPath
from uuid import uuid4

CHECKS = (
    "lint_container_definitions", "validate_podman_quadlets",
    "scan_release_secrets", "audit_candidate_image", "verify_iac_and_scripts",
)
WORKSPACE = Path("/workspace")
POLICIES = Path("/policies")
DB = Path("/opt/offline-dbs")
BIN = Path("/opt/scanners/bin")
LIMIT = 32 * 1024 * 1024
QUADLETS = {".container", ".pod", ".network", ".volume"}
EXECUTABLES = {
    "quadlet": "/usr/lib/systemd/system-generators/podman-system-generator",
    "systemd-analyze": "/usr/bin/systemd-analyze",
}


def safe_path(root, value):
    if not isinstance(value, str) or len(value) > 512 or not value:
        raise ValueError("invalid relative path")
    parts = PurePosixPath(value)
    if parts.is_absolute() or ".." in parts.parts or value != parts.as_posix():
        raise ValueError("invalid relative path")
    target = root
    for part in parts.parts:
        if not re.fullmatch(r"[A-Za-z0-9_.][A-Za-z0-9_.-]*", part):
            raise ValueError("invalid path segment")
        target /= part
        if target.is_symlink():
            raise ValueError("links not accepted")
    if not (target.is_file() or target.is_dir()):
        raise ValueError("expected existing file or directory")
    return target


def snapshot(root):
    """Reject link escapes, special files and untrusted Git/tool configuration."""
    forbidden = {".git", ".semgrepignore", ".opengrepignore", ".checkov.yml",
                 ".checkov.yaml", ".betterleaksignore", ".gitleaksignore",
                 ".betterleaks.toml", ".gitleaks.toml"}
    count = 0
    for _, dirs, files, fd in os.fwalk(root, follow_symlinks=False):
        for name in dirs + files:
            count += 1
            st = os.stat(name, dir_fd=fd, follow_symlinks=False)
            if count > 50_000 or name in forbidden:
                raise ValueError("unsupported snapshot")
            if not (stat.S_ISDIR(st.st_mode) or (stat.S_ISREG(st.st_mode) and st.st_nlink == 1)):
                raise ValueError("unsupported snapshot entry")


def rows(value):
    if not isinstance(value, list) or any(not isinstance(item, dict) for item in value):
        raise ValueError("unexpected scanner schema")
    return value


def severity(value):
    if not isinstance(value, str) or value.upper() not in {
        "NEGLIGIBLE", "UNKNOWN", "LOW", "MEDIUM", "HIGH", "CRITICAL",
    }:
        raise ValueError("unexpected severity")
    return value.upper() in {"HIGH", "CRITICAL"}


def classify(name, doc):
    """Return only blocking counts. No scanner-controlled string crosses MCP."""
    if name in {"hadolint", "betterleaks"}:
        return len(rows(doc))
    if name == "conftest":
        entries = rows(doc)
        if not entries or any(type(r.get("successes")) is not int for r in entries):
            raise ValueError("no policy evaluation")
        failed = sum(len(rows(r.get(k, []))) for r in entries for k in ("failures", "warnings"))
        if not failed and not all(r["successes"] > 0 or rows(r.get("exceptions", [])) for r in entries):
            raise ValueError("no policy coverage")
        return failed
    if name == "trivy":
        if doc.get("SchemaVersion") != 2 or "Results" not in doc or doc.get("ArtifactType") != "container_image":
            raise ValueError("unexpected image report")
        targets = rows([] if doc["Results"] is None else doc["Results"])
        return sum(severity(v["Severity"]) for r in targets
                   for v in rows([] if r.get("Vulnerabilities") is None else r["Vulnerabilities"]))
    if name == "grype":
        if doc["descriptor"]["name"] != "grype":
            raise ValueError("unexpected Grype report")
        return sum(severity(r["vulnerability"]["severity"]) for r in rows(doc["matches"]))
    if name == "dockle":
        details = rows([] if doc["details"] is None else doc["details"])
        if any(r.get("level") not in {"FATAL", "WARN", "INFO", "PASS", "SKIP", "IGNORE"} for r in details):
            raise ValueError("unexpected Dockle level")
        counters = doc["summary"]
        if any(type(counters[k]) is not int or counters[k] < 0 for k in ("fatal", "warn", "pass", "skip", "info")):
            raise ValueError("invalid Dockle counters")
        if not sum(counters[k] for k in ("fatal", "warn", "pass", "skip", "info")):
            raise ValueError("no image checks ran")
        return counters["fatal"] + counters["warn"]
    if name == "syft":
        if doc["bomFormat"] != "CycloneDX" or doc["metadata"]["component"]["type"] != "container":
            raise ValueError("unexpected SBOM")
        return 0
    if name == "opengrep":
        if doc["errors"] or not doc["paths"]["scanned"]:
            raise ValueError("incomplete source scan")
        return len(rows(doc["results"]))
    if name == "checkov":
        reports = rows(doc if isinstance(doc, list) else [doc])
        successes, failures = 0, 0
        for report in reports:
            summary = report["summary"]
            if any(type(summary[k]) is not int or summary[k] < 0
                   for k in ("passed", "failed", "skipped", "parsing_errors")):
                raise ValueError("unexpected Checkov counters")
            if summary["parsing_errors"]:
                raise ValueError("Checkov parse failure")
            successes += summary["passed"]
            failures += summary["failed"] + summary["skipped"]
        if successes + failures == 0:
            raise ValueError("no IaC checks ran")
        return failures
    raise ValueError("unknown scanner")


def launch_process(args, *, timeout, **kwargs):
    with subprocess.Popen(args, start_new_session=True, **kwargs) as proc:
        try:
            return subprocess.CompletedProcess(args, proc.wait(timeout))
        finally:
            # Also terminate helpers left alive by a scanner after it exits.
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass


class Engine:
    def __init__(self, scratch, artifacts, launch=launch_process):
        self.scratch, self.artifacts, self.launch = scratch, artifacts, launch

    def run(self, name, args, codes=(0,), *, timeout=120, extra=None,
            report_file=False, native=False, label=None):
        label = label or name
        result = {"engine": name, "status": "ERROR", "reason": "scanner_error"}
        try:
            with tempfile.TemporaryDirectory(dir=self.scratch) as tmp:
                directory = Path(tmp)
                report = directory / "report.json"
                argv = [EXECUTABLES.get(name, str(BIN / name)), *map(str, args)]
                if report_file:
                    argv += ["--report-path", str(report)]
                env = {
                    "PATH": f"{BIN}:/usr/bin:/bin", "HOME": tmp, "TMPDIR": tmp,
                    "XDG_CONFIG_HOME": tmp, "XDG_CACHE_HOME": tmp, "LANG": "C.UTF-8",
                    "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": "/dev/null",
                    "GIT_NO_REPLACE_OBJECTS": "1", "GIT_TERMINAL_PROMPT": "0",
                    "HADOLINT_DISABLE_IGNORE_PRAGMA": "1",
                    "GRYPE_DB_AUTO_UPDATE": "false", "GRYPE_CHECK_FOR_APP_UPDATE": "false",
                    "GRYPE_DB_VALIDATE_AGE": "true", "GRYPE_DB_CACHE_DIR": str(DB / "grype"),
                    "SYFT_CHECK_FOR_APP_UPDATE": "false", "CHECKOV_SKIP_DOWNLOAD": "true",
                    **(extra or {}),
                }
                stdout = directory / "stdout"
                stderr = directory / "stderr"
                with stdout.open("wb") as out, stderr.open("wb") as err:
                    code = self.launch(argv, shell=False, stdin=subprocess.DEVNULL,
                                       stdout=out, stderr=err, cwd=tmp, env=env,
                                       timeout=timeout).returncode
                if code not in codes or stderr.stat().st_size >= LIMIT:
                    return result
                if native:
                    # Generator may log rejected units even if its process exits 0.
                    if stdout.stat().st_size >= LIMIT:
                        return result
                    # Quadlet --dryrun enables debug logs even on success.
                    blocking = int(code != 0 or (label != "quadlet-dryrun" and stderr.stat().st_size > 0))
                    payload = {"exit_code": code,
                               "stdout": stdout.read_bytes()[:LIMIT].decode(errors="replace"),
                               "stderr": stderr.read_bytes()[:LIMIT].decode(errors="replace")}
                else:
                    source = report if report_file else stdout
                    if not source.is_file() or source.stat().st_size >= LIMIT:
                        return result
                    payload = json.loads(source.read_bytes())
                    blocking = classify(name, payload)
                    if code and not blocking:
                        return result
                    if name == "betterleaks":
                        # Even redacted reports can include nearby secrets and commit messages.
                        payload = {"finding_count": blocking}
                artifact = f"{label}.json"
                with (self.artifacts / artifact).open("x") as out:
                    json.dump(payload, out, ensure_ascii=True)
                return {"engine": name, "status": "FAIL" if blocking else "PASS",
                        "blocking_count": blocking, "artifact": artifact}
        except (OSError, ValueError, TypeError, KeyError, AttributeError,
                RecursionError, subprocess.SubprocessError):
            return result


class Gate:
    def __init__(self, release_id):
        self.release_id = release_id
        self.receipts = {}

    def record(self, check, engines):
        receipt = {
            "check": check, "report_id": uuid4().hex, "engines": engines,
            "status": "PASS" if engines and all(e["status"] == "PASS" for e in engines) else "BLOCK",
        }
        self.receipts[check] = receipt
        return receipt

    def evaluate(self, release_id, reports):
        expected = {r["report_id"] for r in self.receipts.values()}
        valid = (release_id == self.release_id and len(reports) == len(CHECKS)
                 and set(reports) == expected and len(expected) == len(CHECKS))
        blocked = [c for c in CHECKS if self.receipts.get(c, {}).get("status") != "PASS"]
        reason = "reports_missing_or_invalid" if not valid else ("checks_failed" if blocked else "all_passed")
        return {"verdict": "PASS" if valid and not blocked else "BLOCK",
                "reason": reason, "blocked_checks": blocked}


def fresh_trivy():
    for folder in ("db", "java-db"):
        updated = datetime.fromisoformat(json.loads(
            (DB / "trivy" / folder / "metadata.json").read_bytes())["UpdatedAt"])
        if not timedelta(0) <= datetime.now(timezone.utc) - updated <= timedelta(days=3):
            raise ValueError("Trivy database stale")


def verify_archive(image, digest):
    """Select exactly one uncompressed Docker archive; never extract its contents."""
    with image.open("rb") as handle:
        if hashlib.file_digest(handle, "sha256").hexdigest() != digest:
            raise ValueError("candidate digest mismatch")
    with tarfile.open(image, mode="r:") as archive:
        manifest = None
        for index, member in enumerate(archive):
            if index >= 4096:
                raise ValueError("too many archive members")
            if member.name == "manifest.json":
                if manifest is not None or not member.isfile() or member.size > 1024 * 1024:
                    raise ValueError("invalid archive manifest")
                with archive.extractfile(member) as handle:
                    manifest = rows(json.load(handle))
        if manifest is None or len(manifest) != 1 or not isinstance(manifest[0].get("Config"), str):
            raise ValueError("expected one Docker image")


class Release:
    def __init__(self, plan, scratch, artifacts):
        required = {"release_id", "definitions", "quadlet_dir", "image_tar_path", "image_tar_sha256",
                    "iac_path", "scan_git_history"}
        if not isinstance(plan, dict) or set(plan) != required:
            raise ValueError("invalid release plan")
        if not re.fullmatch(r"[A-Za-z0-9_.-]{1,96}", plan["release_id"]):
            raise ValueError("invalid release id")
        if type(plan["scan_git_history"]) is not bool:
            raise ValueError("invalid history selection")
        if not re.fullmatch(r"[0-9a-f]{64}", plan["image_tar_sha256"]):
            raise ValueError("invalid archive digest")
        snapshot(WORKSPACE)
        self.plan = plan
        self.gate = Gate(plan["release_id"])
        self.engine = Engine(scratch, artifacts)
        self.definitions = plan["definitions"]
        if (not isinstance(self.definitions, dict) or not 1 <= len(self.definitions) <= 16
                or not all(p in {"docker", "yaml", "ini"} for p in self.definitions.values())
                or "docker" not in self.definitions.values()):
            raise ValueError("invalid definitions")
        if not all(safe_path(WORKSPACE, p).is_file() for p in self.definitions):
            raise ValueError("expected definition files")
        for k in ("quadlet_dir", "iac_path"):
            if not safe_path(WORKSPACE, plan[k]).is_dir():
                raise ValueError("expected release directory")
        image = safe_path(WORKSPACE, plan["image_tar_path"])
        if image.suffix != ".tar" or not image.is_file():
            raise ValueError("expected image archive")

    def verify(self, check):
        if check not in self.gate.receipts:
            try:
                engines = getattr(self, check)()
            except (OSError, ValueError, TypeError, KeyError, RecursionError, tarfile.TarError):
                engines = [{"status": "ERROR", "reason": "check_precondition_failed"}]
            self.gate.record(check, engines)
        return self.gate.receipts[check]

    def conftest(self, target, parser, label):
        return self.engine.run("conftest", [
            "test", "--policy", POLICIES / "rego" / parser, "--parser", "dockerfile" if parser == "docker" else parser,
            "--output", "json", "--fail-on-warn", target,
        ], (0, 1, 2), label=label)

    def lint_container_definitions(self):
        results = []
        for i, (path, parser) in enumerate(sorted(self.definitions.items())):
            target = safe_path(WORKSPACE, path)
            if parser == "docker":
                results.append(self.engine.run("hadolint", ["--format", "json", target],
                                               (0, 1), label=f"hadolint-{i}"))
            results.append(self.conftest(target, parser, f"conftest-{i}"))
        return results

    def validate_podman_quadlets(self):
        root = safe_path(WORKSPACE, self.plan["quadlet_dir"])
        entries = sorted(root.iterdir())
        if (not 1 <= len(entries) <= 32 or not all(p.is_file() and p.suffix in QUADLETS
                and re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.-]*", p.name) for p in entries)):
            raise ValueError("unsupported Quadlet layout")
        env = {"QUADLET_UNIT_DIRS": str(root)}
        results = [self.conftest(p, "ini", f"quadlet-ini-{i}") for i, p in enumerate(entries)]
        results.append(self.engine.run("quadlet", ["--dryrun"], (0, 1), native=True, extra=env,
                                       label="quadlet-dryrun"))
        with tempfile.TemporaryDirectory(dir=self.engine.scratch) as tmp:
            out = Path(tmp)
            results.append(self.engine.run("quadlet", [out, out, out], (0, 1), native=True, extra=env))
            units = sorted(out.glob("*.service"))
            if len(units) != len(entries) or any(p.is_symlink() or not p.is_file() for p in units):
                raise ValueError("incomplete generation")
            results.append(self.engine.run("systemd-analyze", [
                "--generators=no", "--recursive-errors=yes", "verify", *units,
            ], (0, 1), native=True))
        return results

    def scan_release_secrets(self):
        args = ["--report-format", "json", "--redact=100", "--exit-code", "17",
                "--ignore-gitleaks-allow", "--gitleaks-ignore-path", "/dev/null"]
        results = [self.engine.run("betterleaks", ["dir", WORKSPACE, *args], (0, 17),
                                   report_file=True)]
        if self.plan["scan_git_history"]:
            history = POLICIES / "trusted-history.git"
            if not (history / "HEAD").is_file():
                raise ValueError("trusted history missing")
            results.append(self.engine.run("betterleaks", [
                "git", history, "--log-opts=--all --no-ext-diff --no-textconv", *args,
            ], (0, 17), report_file=True, label="betterleaks-history"))
        return results

    def audit_candidate_image(self):
        fresh_trivy()
        image = safe_path(WORKSPACE, self.plan["image_tar_path"])
        verify_archive(image, self.plan["image_tar_sha256"])
        results = [
            self.engine.run("trivy", [
                "--cache-dir", DB / "trivy", "image", "--input", image,
                "--offline-scan", "--skip-db-update", "--skip-java-db-update",
                "--skip-check-update", "--skip-version-check", "--disable-telemetry",
                "--cache-backend", "memory", "--scanners", "vuln", "--ignorefile",
                POLICIES / ".trivyignore", "--format", "json",
            ], timeout=300),
            self.engine.run("dockle", [
                "--input", image, "--exit-code", "17", "--exit-level", "warn", "--format", "json",
            ], (0, 17), timeout=180),
            self.engine.run("syft", [f"docker-archive:{image}", "-o", "cyclonedx-json"], timeout=300),
        ]
        if results[-1]["status"] == "PASS":
            results.append(self.engine.run("grype", [
                f"sbom:{self.engine.artifacts / 'syft.json'}", "-o", "json",
                "--config", POLICIES / "grype.yaml",
            ], timeout=300))
        return results

    def verify_iac_and_scripts(self):
        target = safe_path(WORKSPACE, self.plan["iac_path"])
        return [
            self.engine.run("opengrep", [
                "scan", "--config", POLICIES / "opengrep", "--strict", "--json", "--metrics=off",
                "--disable-version-check", "--disable-nosem", "--no-git-ignore", target,
            ], timeout=300),
            self.engine.run("checkov", [
                "--directory", target, "--config-file", POLICIES / "checkov.yaml",
                "--framework", "terraform,kubernetes", "--skip-download",
                "--download-external-modules", "false", "--output", "json", "--compact", "--quiet",
            ], (0, 1), timeout=300),
        ]
