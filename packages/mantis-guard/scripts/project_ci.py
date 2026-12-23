"""Install local checks and retire only byte-identical toolkit workflows."""

import fcntl
import hashlib
import json
import os
import runpy
import subprocess
import tempfile
import time
from pathlib import Path

from ci_profiles import components

PACKAGE = Path(__file__).resolve().parents[1]
PACKAGES = PACKAGE.parent
SOURCE = PACKAGES.parent
SHARE = SOURCE if (SOURCE / "install/ci").is_dir() else PACKAGES.parents[1] / "share/agent-code-toolkit"
BINS = SOURCE / "bin" if SHARE == SOURCE else PACKAGES.parents[1] / "bin"
RETIRED = json.loads((SHARE / "install/ci/retired.json").read_bytes())
MANAGED = ".agent-code-toolkit"
IGNORED = {MANAGED, "node_modules", ".venv", "venv", "vendor", "dist", "build", "__pycache__", "coverage"}


GIT = runpy.run_path(str(SHARE / "install/codex-workspace.py"))


def github_root(target):
    read = GIT["git_read"]
    deadline = time.monotonic() + 10
    path = read(target, "rev-parse", "--show-toplevel", deadline=deadline)
    if path:
        root = Path(os.fsdecode(path.removesuffix(b"\n")))
        origin = read(root, "config", "--local", "--no-includes", "--null", "--get-all",
                      "remote.origin.url", deadline=deadline)
        if origin and GIT["origin_slug"](origin):
            return root
    return None


def sources(root):
    raw = GIT["git_read"](root, "ls-files", "-z", "--cached", "--others", "--exclude-standard",
                          deadline=time.monotonic() + 10, limit=32 * 1024 * 1024)
    if raw is None:
        raise ValueError("inventário de arquivos Git indisponível")
    result = {}
    for item in raw.split(b"\0"):
        if item:
            rel = Path(os.fsdecode(item))
            path = root / rel
            if not IGNORED.intersection(rel.parts) and path.resolve() == path and path.is_file():
                result[rel] = path
    return result


def checked(path):
    if path.resolve() != path or (path.exists() and not path.is_file()):
        raise ValueError(f"destino inválido {path.name}")
    return path.read_bytes() if path.exists() else None


def digest(data):
    return hashlib.sha256(data).hexdigest()


def atomic(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=path.parent) as staging:
        staged = Path(staging) / "new"
        staged.write_bytes(data)
        staged.replace(path)


def retirement(root):
    directory = root / ".github/workflows"
    if directory.resolve() != directory or (directory.exists() and not directory.is_dir()):
        raise ValueError("diretório de workflows inválido")
    plan = {}
    if not directory.exists():
        return plan
    for path in sorted(directory.iterdir()):
        name = path.stem.lower()
        if path.suffix.lower() not in {".yml", ".yaml"}:
            continue
        if name not in {"agent-code-toolkit", "mantis"} and not name.startswith(("agent-code-toolkit-", "mantis-")):
            continue
        data = checked(path)
        if data is None or digest(data) != RETIRED.get(name):
            raise ValueError(f"workflow desconhecido ou editado: {path.name!r}")
        backup = root / ".git/toolkit-retired" / (path.name + "." + digest(data))
        if not (root / ".git").is_dir() or checked(backup) not in (None, data):
            raise ValueError("backup de workflow indisponível")
        plan[path] = (backup, data)
    return plan


def retire(plan, dry):
    for path, (backup, data) in plan.items():
        print(f"Arquivar {path.name!r} em .git/toolkit-retired")
        if not dry:
            backup.parent.mkdir(mode=0o700, exist_ok=True)
            if checked(backup) is None:
                atomic(backup, data)
                backup.chmod(0o600)
            if checked(backup) != data or checked(path) != data:
                raise ValueError("workflow ou backup divergente")
    if dry:
        return
    removed = {}
    try:
        for path, (_, data) in plan.items():
            if checked(path) != data:
                raise ValueError("workflow alterado durante a migração")
            path.unlink()
            removed[path] = data
    except (ValueError, OSError):
        for path, data in removed.items():
            with path.open("xb") as stream:
                stream.write(data)
        raise


def bundle(profiles):
    base = SHARE / "install"
    assets = {name: base / "ci" / name for name in ("check.sh", "run-checks.py", "node-version")}
    assets["code-check"] = BINS / "code-check"
    for name in ("pins.sh", "lib/common.sh", "lib/tools.sh"):
        assets[f"install/{name}"] = base / name
    selected = {p for row in profiles for p in row["profiles"]}
    for lang in selected.intersection({"python", "typescript"}):
        assets[f"rules/{lang}.yml"] = PACKAGE / f"templates/mantis-{lang}/.rules/ast-grep-rules.yml"
    if any("mcp-python-security" in row["checks"] for row in profiles):
        scanner = PACKAGES / "mcp-python-security"
        files = [scanner / "pyproject.toml", scanner / "uv.lock"]
        files.extend(p for p in (scanner / "src/mcp_python_security").rglob("*")
                     if p.suffix in {".py", ".yml", ".toml"})
        for file in files:
            assets[f"packages/mcp-python-security/{file.relative_to(scanner)}"] = file
    if any(row.get("security_db") for row in profiles):
        assets["scripts/setup-python-security-tools.sh"] = SHARE / "scripts/setup-python-security-tools.sh"
    content = {name: path.read_bytes() for name, path in assets.items()}
    content["profiles.json"] = (json.dumps(profiles, indent=2, ensure_ascii=False) + "\n").encode()
    return content


def deploy(root, profiles, dry):
    plan = retirement(root)
    directory = root / MANAGED
    if directory.resolve() != directory or (directory.exists() and not directory.is_dir()):
        raise ValueError("diretório de verificações inválido")
    writes, obsolete = {}, []
    ledger = directory / "managed.json"
    recorded = json.loads(checked(ledger) or b"{}")
    if not isinstance(recorded, dict):
        raise ValueError("inventário CI inválido")
    content = bundle(profiles)
    for name in sorted(set(recorded) | set(content)):
        rel = Path(name)
        if rel.is_absolute() or ".." in rel.parts or str(rel) != name or name == ledger.name:
            raise ValueError("inventário CI inválido")
        path = directory / rel
        current = checked(path)
        if current == content.get(name):
            continue
        if current is not None and recorded.get(name) != digest(current):
            raise ValueError(f"arquivo local alterado: {MANAGED}/{name}")
        if name in content:
            writes[path] = content[name]
        elif current is not None:
            obsolete.append(path)
    state = (json.dumps({k: digest(v) for k, v in content.items()}, sort_keys=True, indent=2) + "\n").encode()
    for path, data in writes.items():
        print(f"Gravar {str(path.relative_to(root))!r}")
        if not dry:
            atomic(path, data)
    for path in obsolete:
        print(f"Retirar {str(path.relative_to(root))!r}")
        if not dry:
            path.unlink()
    if checked(ledger) != state:
        print(f"Gravar {MANAGED}/managed.json")
        if not dry:
            atomic(ledger, state)
    if not dry:
        local_hook(root, "install")
    retire(plan, dry)


def local_hook(root, action):
    subprocess.run([str(BINS / "mantis-init"), "--local-pre-push", action, str(root)],
                   stdin=subprocess.DEVNULL, check=True, timeout=20)


def configure(root, files, template, selected, scaffold, dry):
    # Serialize competing installers without adding a lockfile to the checkout.
    fd = os.open(root, os.O_RDONLY)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        local_hook(root, "plan")
        for path in scaffold:
            rel = path.relative_to(template)
            if not (root / rel).exists():
                files[rel] = path
        rows = components(files, runpy.run_path(str(BINS / "code-check")))
        if not rows and selected in {"docs", "runbooks", "automation", "react"}:
            rows.append({"path": ".", "profiles": [selected], "evidence": [".ls-lint.yml"],
                         "checks": [], "omitted": []})
        if not rows:
            plan = retirement(root)
            if not dry:
                local_hook(root, "install")
            retire(plan, dry)
            print("[INFORMAÇÃO] Nenhuma verificação de CI aplicável.")
            return
        print(f"[INFORMAÇÃO] Verificações locais em {str(root)!r}. Verificador global: ls-lint.")
        for row in rows:
            print(json.dumps(row, ensure_ascii=True))
        deploy(root, rows, dry)
    finally:
        os.close(fd)
