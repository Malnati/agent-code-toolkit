"""Run trusted analyzers with fixed options against a private snapshot."""

import json
import os
import re
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path

from detect_secrets.core.scan import scan_file
from detect_secrets.settings import default_settings
from packaging.requirements import InvalidRequirement, Requirement

from .findings import LEVELS, finding
from .workspace import ScanError

CONFIG = Path(__file__).resolve().parent


def run_json(name, arguments, cwd, accepted=(0,), timeout=30):
    # External binary locations are selected only by the operator, never by a tool request.
    scripts = Path(sys.executable).parent
    tool_dir = Path(os.environ.get("PYTHON_SECURITY_TOOL_DIR", scripts))
    executable = (tool_dir if name in {"ast-grep", "trivy"} else scripts) / name
    env = {
        "PATH": os.defpath,
        "HOME": str(cwd),
        "TMPDIR": str(cwd),
        "LC_ALL": "C",
        "PYTHONUTF8": "1",
        "PYTHONNOUSERSITE": "1",
        "NO_COLOR": "1",
    }
    try:
        with (cwd / "scanner-output.json").open("w+b") as output:
            result = subprocess.run(
                [str(executable.resolve()), *arguments], cwd=cwd, env=env,
                stdin=subprocess.DEVNULL, stdout=output, stderr=subprocess.DEVNULL,
                shell=False, timeout=timeout, check=False,
            )
            if result.returncode not in accepted:
                raise ScanError(f"{name} falhou (código {result.returncode}).")
            if output.tell() > 32 * 1024 * 1024:
                raise ScanError(f"{name} excedeu o limite de saída.")
            output.seek(0)
            if name == "ast-grep" and result.returncode == 1 and not output.peek(1):
                return []
            return json.load(output)
    except subprocess.TimeoutExpired:
        raise ScanError(f"{name} excedeu o tempo de análise.") from None
    except OSError:
        raise ScanError(f"{name} está indisponível.") from None
    except (ValueError, RecursionError):
        raise ScanError(f"{name} retornou JSON inválido.") from None


def analyze_python(snapshot, scratch):
    if not any(path.suffix in {".py", ".pyi"} for path in snapshot.rglob("*")):
        return

    def relative(filename):
        return Path(filename).relative_to(snapshot).as_posix()

    ruff = run_json("ruff", ["check", "--config", str(CONFIG / "scanner.toml"),
                            "--ignore-noqa", "--no-respect-gitignore", "--no-cache", "--output-format", "json",
                            str(snapshot)], scratch, (0, 1))
    for row in ruff:
        yield finding(relative(row["filename"]), row["location"]["row"], row["location"]["column"],
                      row["code"], "HIGH" if row["code"] == "invalid-syntax" else "MEDIUM")

    bandit = run_json("bandit", ["-q", "-r", "--ignore-nosec", "-f", "json",
                                str(snapshot)], scratch, (0, 1))
    if bandit["errors"]:
        raise ScanError("Bandit não conseguiu analisar todos os arquivos.")
    for row in bandit["results"]:
        yield finding(relative(row["filename"]), row["line_number"], row["col_offset"] + 1,
                      row["test_id"], row["issue_severity"], row.get("issue_cwe", {}).get("id"))

    structural = run_json("ast-grep", ["scan", "--config", str(CONFIG / "ast-grep.yml"),
                                     "--no-ignore", "hidden", "--no-ignore", "vcs",
                                     "--no-ignore", "dot", "--json=compact", str(snapshot)],
                          scratch, (0, 1))
    for row in structural:
        start = row["range"]["start"]
        yield finding(relative(row["file"]), start["line"] + 1, start["column"] + 1,
                      row["ruleId"], "HIGH")

    with default_settings() as settings:
        settings.disable_filters(
            "detect_secrets.filters.common.is_ignored_due_to_verification_policies",
            "detect_secrets.filters.allowlist.is_line_allowlisted",
        )
        for path in sorted(snapshot.rglob("*")):
            if path.suffix not in {".py", ".pyi"}:
                continue
            for match in scan_file(str(path)):
                yield finding(relative(path), match.line_number, 1, "SECRET", "HIGH")


def exact_requirements(raw):
    for value in raw:
        try:
            requirement = Requirement(value)
        except InvalidRequirement:
            raise ScanError("Dependência inválida ou não suportada pela auditoria offline.") from None
        specifiers = list(requirement.specifier)
        if (requirement.url or len(specifiers) != 1 or specifiers[0].operator != "=="
                or specifiers[0].version.endswith(".*")):
            raise ScanError("Fixe a versão da dependência ou forneça um uv.lock.")
        yield f"{requirement.name}=={specifiers[0].version}"


def advisory_value(value):
    # Ignore control characters and arbitrary markup emitted from package metadata.
    return re.sub(r"[^a-zA-Z0-9_.+,! -]", "", value)[:100]


def analyze_dependencies(snapshot, scratch, cache: Path | None):
    dependencies = scratch / "dependencies"
    dependencies.mkdir()
    manifests = {}
    for path in sorted(snapshot.rglob("*")):
        if path.name not in {"uv.lock", "requirements.txt", "pyproject.toml"}:
            continue
        relative = path.relative_to(snapshot)
        output = dependencies / str(len(manifests)) / path.name
        if path.name == "pyproject.toml":
            if path.with_name("uv.lock").exists():
                continue
            project = tomllib.loads(path.read_text("utf-8"))
            if "build-system" not in project and "project" not in project and not project.get("dependency-groups"):
                continue
            metadata = project.get("project", {})
            if "dependencies" in metadata.get("dynamic", []) or "optional-dependencies" in metadata.get("dynamic", []):
                raise ScanError("Dependências dinâmicas exigem um uv.lock.")
            groups = [metadata.get("dependencies", []), project.get("build-system", {}).get("requires", [])]
            groups.extend(metadata.get("optional-dependencies", {}).values())
            dev_groups = project.get("dependency-groups", {})
            groups.extend([entry for entry in group if isinstance(entry, str)] for group in dev_groups.values())
            lines = sorted(set(exact_requirements(item for group in groups for item in group)))
            if not lines:
                continue
            output = output.with_name("requirements.txt")
            output.parent.mkdir(parents=True, exist_ok=True)
            output.write_text("\n".join(lines) + "\n", encoding="utf-8")
        elif path.name == "requirements.txt":
            raw = [line.split(" #", 1)[0].strip() for line in path.read_text("utf-8").splitlines()]
            lines = sorted(set(exact_requirements(line for line in raw if line and not line.startswith("#"))))
            if not lines:
                continue
            output.parent.mkdir(parents=True, exist_ok=True)
            output.write_text("\n".join(lines) + "\n", encoding="utf-8")
        else:
            lock = tomllib.loads(path.read_text("utf-8"))
            if lock.get("version") != 1 or not isinstance(lock.get("package"), list):
                raise ScanError("Formato uv.lock não suportado.")
            output.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, output)
        manifests[output.relative_to(dependencies).as_posix()] = relative.as_posix()

    if not manifests:
        return
    if cache is None or not (cache / "db" / "trivy.db").is_file() or not (cache / "db" / "metadata.json").is_file():
        raise ScanError("Configure OFFLINE_CACHE_DIR com o banco local do Trivy.")
    # Use absolute targets and explicit flags. An empty ignore file prevents inherited policy.
    ignore = scratch / "empty.trivyignore"
    ignore.touch()
    result = run_json("trivy", ["fs", "--scanners", "vuln", "--offline-scan", "--skip-db-update",
                               "--skip-java-db-update", "--skip-version-check", "--disable-telemetry",
                               "--cache-dir", str(cache), "--cache-backend", "memory",
                               "--ignorefile", str(ignore), "--format", "json", "--quiet",
                               str(dependencies)], scratch, timeout=60)
    for entry in result.get("Results", []):
        for row in entry.get("Vulnerabilities") or []:
            manifest = manifests[entry["Target"]]
            severity = row["Severity"] if row["Severity"] in LEVELS else "MEDIUM"
            entry_finding = finding(manifest, 1, 1, row["VulnerabilityID"], severity)
            package = advisory_value(row["PkgName"])
            installed = advisory_value(row["InstalledVersion"])
            entry_finding["message"] = f"Dependência vulnerável: {package} {installed}."
            fixed = advisory_value(row.get("FixedVersion") or "")
            entry_finding["suggestion"] = (f"Atualize para uma versão corrigida: {fixed}." if fixed
                                           else "Remova ou substitua a dependência afetada.")
            yield entry_finding
