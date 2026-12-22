"""Select component-scoped quality checks from local manifests and source files."""

import json
import re
import tomllib
from pathlib import Path

PYTHON = {".py", ".pyi"}
TYPESCRIPT = {".ts", ".tsx", ".mts", ".cts"}
PY_MARKERS = {"pyproject.toml", "manage.py", "requirements.txt", "uv.lock"}
LOCKS = {"package-lock.json", "npm-shrinkwrap.json"}


def closest(directory, roots):
    return next((p for p in (directory, *directory.parents) if p in roots), None)


def pinned(lines):
    entries = (line.split("#", 1)[0].strip() for line in lines)
    return all(re.fullmatch(r"[\w.\[\],-]+==[\w.!+-]+(?:\s*;.+)?", line) for line in entries if line)


def python_checks(sources, paths, scope, entry):
    checks, omitted = entry["checks"], entry["omitted"]
    checks.extend(["ruff", "ast-python"])
    manifest = scope / "pyproject.toml"
    try:
        metadata = tomllib.loads(sources[manifest].read_text()) if manifest in paths else {}
    except (ValueError, UnicodeError):
        omitted.append("basedpyright, django-check, mcp-python-security: pyproject.toml inválido")
        return
    if "basedpyright" in metadata.get("tool", {}) or scope / "pyrightconfig.json" in paths:
        checks.append("basedpyright")
    lock = closest(scope, {p.parent for p in paths if p.name == "uv.lock"})
    requires = scope / "requirements.txt"
    requirements_ok = requires in paths and pinned(sources[requires].read_text().splitlines())
    if lock is not None:
        entry["uv_root"] = str(lock)
    elif requirements_ok:
        entry["requirements"] = str(requires)
    manage = scope / "manage.py"
    settings = any(p.name == "settings.py" and p.is_relative_to(scope) for p in paths)
    project = metadata.get("project", {})
    dependencies = project.get("dependencies", [])
    django = any(re.match(r"django\b", d, re.I) for d in dependencies)
    if ((manage in paths and (settings or django or "django.core.management" in sources[manage].read_text()))
            or (django and settings)):
        entry["profiles"].append("django")
        entry["evidence"].append(str(manage if manage in paths else manifest))
        if manage not in paths:
            omitted.append("django-check: manage.py ausente no componente")
        elif lock is not None or requirements_ok:
            checks.append("django-check")
        else:
            omitted.append("django-check: forneça uv.lock ou requirements.txt com versões fixadas")
    groups = [dependencies, metadata.get("build-system", {}).get("requires", [])]
    groups.extend(project.get("optional-dependencies", {}).values())
    groups.extend(metadata.get("dependency-groups", {}).values())
    resolved = (not set(project.get("dynamic", [])) & {"dependencies", "optional-dependencies"}
                and all(pinned(d for d in group if isinstance(d, str)) for group in groups))
    if (resolved or scope / "uv.lock" in paths) and (requires not in paths or requirements_ok):
        checks.append("mcp-python-security")
        entry["security_db"] = scope / "uv.lock" in paths or requirements_ok or any(groups)
    else:
        omitted.append("mcp-python-security: auditoria requer dependências resolvidas")


def single_spa(pkg):
    groups = ("dependencies", "devDependencies", "peerDependencies")
    return isinstance(pkg, dict) and any(
        dep == "single-spa" or dep.startswith("single-spa-")
        for group in groups if isinstance(pkg.get(group), dict) for dep in pkg[group]
    )


def read_package(path):
    try:
        pkg = json.loads(path.read_text())
        return pkg if isinstance(pkg, dict) else None
    except (UnicodeError, ValueError):
        return None


def typescript_checks(packages, locks, paths, scope, entry, checker):
    if "typescript" in entry["profiles"]:
        entry["checks"].append("ast-typescript")
    package = scope / "package.json"
    pkg = packages.get(scope, {})
    if pkg is None:
        entry["omitted"].append("checks npm: package.json inválido")
        return
    if single_spa(pkg):
        if "single-spa" not in entry["profiles"]:
            entry["profiles"].append("single-spa")
        if str(package) not in entry["evidence"]:
            entry["evidence"].append(str(package))
    lock = closest(scope, locks)
    if lock is not None and scope != lock and str(scope.relative_to(lock)) not in locks[lock]:
        lock = None
    if lock is not None:
        entry["npm_root"] = str(lock)
    scripts = pkg.get("scripts") or {}
    ancestors = [base for base in (scope, *scope.parents) if lock is not None and base.is_relative_to(lock)]
    if not ancestors:
        ancestors = [scope]
    for label, enabled in (
        ("typecheck", "typecheck" in scripts),
        ("tsc", "typecheck" not in scripts and scope / "tsconfig.json" in paths),
        ("eslint", any(base / name in paths for base in ancestors for name in checker["ESLINT_CONFIG_NAMES"])
         or any("eslintConfig" in (packages.get(base) or {}) for base in ancestors)),
        ("prettier", any(base / name in paths for base in ancestors for name in checker["PRETTIER_CONFIG_NAMES"])
         or any("prettier" in (packages.get(base) or {}) for base in ancestors)),
    ):
        if enabled and lock is not None:
            entry["checks"].append(label)
        elif enabled:
            entry["omitted"].append(f"{label}: forneça um lockfile npm")


def components(sources, checker):
    paths = set(sources)
    py_roots = {p.parent for p in paths if p.name in PY_MARKERS}
    ts_roots = {p.parent for p in paths if p.name == "package.json"}
    scopes = {}
    for path in sorted(paths):
        if path.suffix in PYTHON:
            lang, roots = "python", py_roots
        elif path.suffix in TYPESCRIPT or path.name == "tsconfig.json":
            lang, roots = "typescript", ts_roots
        else:
            continue
        scope = closest(path.parent, roots) or Path()
        scopes.setdefault(scope, {}).setdefault(lang, path)

    locks = {}
    for p in sorted(paths):
        if p.name in LOCKS:
            manifest = read_package(sources[p]) or {}
            locks[p.parent] = manifest.get("packages") or {}
    packages = {p: read_package(sources[p / "package.json"]) for p in ts_roots}
    for scope in sorted(ts_roots):
        package = scope / "package.json"
        if single_spa(packages[scope]):
            scopes.setdefault(scope, {})["single-spa"] = package

    result = []
    for scope, evidence in sorted(scopes.items()):
        entry = {"path": str(scope), "profiles": sorted(evidence),
                 "evidence": [str(p) for p in evidence.values()], "checks": [], "omitted": []}
        if "python" in evidence:
            python_checks(sources, paths, scope, entry)
        if {"typescript", "single-spa"}.intersection(evidence):
            typescript_checks(packages, locks, paths, scope, entry, checker)
        result.append(entry)
    return result
