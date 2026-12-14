"""Execute the installed quality plan in an isolated checkout snapshot."""

import json
import os
import runpy
import secrets
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

BUNDLE = Path(__file__).resolve().parent
CHECKER = runpy.run_path(str(BUNDLE / "code-check"))
SUFFIXES = {"python": {".py", ".pyi"}, "typescript": {".ts", ".tsx", ".mts", ".cts", ".js", ".jsx", ".mjs", ".cjs"}}
IGNORED = {".git", "node_modules", ".venv", "venv", "__pycache__", "build", "dist", "coverage", "vendor"}


def run(label, command, cwd):
    print(f"[CI] {label} ({cwd.name})", flush=True)
    ok, detail = CHECKER["_run"](label, [str(arg) for arg in command], cwd)
    if not ok:
        raise ValueError(f"{label}: {detail}")


def inventory(root, scopes):
    files = {}
    for language, suffixes in SUFFIXES.items():
        owners = {root / row["path"] for row in scopes if language in row["profiles"]
                  or (language == "typescript" and "single-spa" in row["profiles"])}
        for owner in owners:
            selected = []
            for base, dirs, names in os.walk(owner):
                directory = Path(base)
                dirs[:] = sorted(d for d in dirs if d not in IGNORED and directory / d not in owners)
                for name in sorted(names):
                    path = directory / name
                    if not path.is_symlink() and path.suffix in suffixes:
                        selected.append(path)
            files[owner, language] = selected
    return files


def batches(label, command, paths, cwd):
    for offset in range(0, len(paths), 100):
        run(label, [*command, "--", *paths[offset:offset + 100]], cwd)


def scan_security(source, paths):
    with tempfile.TemporaryDirectory() as temporary:
        snapshot = Path(temporary)
        for path in (*paths, *(source / n for n in ("pyproject.toml", "requirements.txt", "uv.lock"))):
            if path.is_file() and not path.is_symlink():
                target = snapshot / path.relative_to(source)
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(path, target)
        os.environ["ALLOWED_WORKSPACE_DIR"] = str(snapshot)
        run("mcp-python-security", [os.environ["TOOLKIT_SECURITY_CLI"], "--check", ".", "--severity", "HIGH"], snapshot)


def npm_binary(name, cwd, lock_root):
    for base in (cwd, *cwd.parents):
        if base.is_relative_to(lock_root):
            executable = base / "node_modules/.bin" / name
            if executable.is_file():
                return executable
    raise ValueError(f"{name} ausente nas dependências instaladas")


def check(root, scopes):
    selected = inventory(root, scopes)
    npm_ready = set()
    formatted = set()
    python_envs = {}
    run("ls-lint", ["ls-lint"], root)
    for row in scopes:
        cwd = root / row["path"]
        checks = set(row["checks"])
        python = Path(sys.executable)
        if checks & {"basedpyright", "django-check"} and ("uv_root" in row or "requirements" in row):
            key = row.get("requirements", row.get("uv_root"))
            if key not in python_envs:
                venv = (cwd if "requirements" in row else root / key) / ".venv"
                if "requirements" in row:
                    run("uv venv", ["uv", "venv", venv], cwd)
                    run("uv pip", ["uv", "pip", "install", "--python", venv / "bin/python", "-r", root / key], cwd)
                else:
                    os.environ["UV_PROJECT_ENVIRONMENT"] = str(venv)
                    run("uv sync", ["uv", "sync", "--locked"], root / key)
                python_envs[key] = venv / "bin/python"
            python = python_envs[key]
        if checks & {"typecheck", "tsc", "eslint", "prettier"}:
            npm = root / row["npm_root"]
            if npm not in npm_ready:
                run("npm ci", ["npm", "ci", "--no-audit", "--no-fund"], npm)
                npm_ready.add(npm)
        for label in row["checks"]:
            if label == "ruff":
                batches(label, ["ruff", "check", "--force-exclude"], selected[cwd, "python"], cwd)
            elif label.startswith("ast-"):
                language = label.removeprefix("ast-")
                paths = selected[cwd, language]
                config = next((p / "sgconfig.yml" for p in (cwd, *cwd.parents)
                               if p.is_relative_to(root) and (p / "sgconfig.yml").is_file()), None)
                minimum = BUNDLE / "rules" / f"{language}.yml"
                if config:
                    batches(label, ["ast-grep", "scan", "--config", config], paths, cwd)
                # A configured root can carry only the other language's MANTIS rules.
                default_rules = config.parent / ".rules/ast-grep-rules.yml" if config else None
                if not (default_rules and default_rules.is_file()
                        and config.read_text().strip() == CHECKER["AST_LAYOUT"]
                        and default_rules.read_bytes() == minimum.read_bytes()):
                    batches(label, ["ast-grep", "scan", "--rule", minimum], paths, cwd)
            elif label == "mcp-python-security":
                scan_security(cwd, selected[cwd, "python"])
            elif label == "basedpyright":
                run(label, [label, "--pythonpath", python], cwd)
            elif label == "django-check":
                os.environ.setdefault("DJANGO_SECRET_KEY", secrets.token_urlsafe(48))
                run(label, [python, "manage.py", "check"], cwd)
            elif label == "typecheck":
                run(label, ["npm", "run", "typecheck"], cwd)
            elif label == "tsc":
                run(label, [npm_binary("tsc", cwd, npm), "--noEmit"], cwd)
            elif label in ("eslint", "prettier"):
                command = [npm_binary(label, cwd, npm)]
                if label == "prettier":
                    # The lock root owns the workspace-wide ignore file and invocation.
                    # Prettier resolves per-file configuration when walking the workspace.
                    if npm not in formatted:
                        run(label, [command[0], "--check", "."], npm)
                        formatted.add(npm)
                else:
                    batches(label, command, selected[cwd, "typescript"], cwd)
            elif label != "ls-lint":
                raise ValueError(f"Verificador desconhecido: {label}")


if __name__ == "__main__":
    try:
        check(Path(sys.argv[1]).resolve(), json.loads((BUNDLE / "profiles.json").read_text()))
    except (KeyError, ValueError, OSError, subprocess.SubprocessError) as exc:
        sys.exit(f"[ERRO] Verificação incompleta ({exc}). Próximo passo: revise a etapa indicada.")
