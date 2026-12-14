"""Install the reproducible CI bundle and rotate official workflow releases."""

import fcntl
import hashlib
import json
import os
import re
import runpy
import tempfile
import time
from pathlib import Path

from ci_profiles import components

PACKAGE = Path(__file__).resolve().parents[1]
PACKAGES = PACKAGE.parent
SOURCE = PACKAGES.parent
SHARE = SOURCE if (SOURCE / "install/ci").is_dir() else PACKAGES.parents[1] / "share/agent-code-toolkit"
BINS = SOURCE / "bin" if SHARE == SOURCE else PACKAGES.parents[1] / "bin"
RELEASE = re.compile(r"agent-code-toolkit-v(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)\.yml")
LEGACY = "agent-code-toolkit.yml"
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


def versions(directory):
    return {tuple(map(int, m.groups())): p for p in directory.glob("agent-code-toolkit-v*.yml")
            if (m := RELEASE.fullmatch(p.name))}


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


def backup_name(path, content):
    suffix = "-custom"
    index = 1
    while True:
        dest = path.with_stem(path.stem + suffix)
        existing = checked(dest)
        if existing is None or existing == content:
            return dest
        index += 1
        suffix = f"-custom-{index}"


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


def deploy(root, profiles, dry, catalog=None):
    templates = versions(catalog or SHARE / "install/ci/workflows")
    latest = max(templates)
    workflows = root / ".github/workflows"
    directory = root / MANAGED
    for folder in (directory, workflows):
        if folder.resolve() != folder or (folder.exists() and not folder.is_dir()):
            raise ValueError(f"destino inválido {folder.relative_to(root)}")
    installed = versions(workflows)
    if installed and max(installed) > latest:
        print("[AVISO] Workflow instalado é mais recente. Próximo passo: atualize o toolkit.")
        return
    official = templates[latest]
    destination = workflows / official.name
    canonical = official.read_bytes()
    writes, obsolete, backups = {}, [], {}
    candidates = [*installed.items(), (None, workflows / LEGACY)]
    for version, path in candidates:
        data = checked(path)
        if data is None:
            continue
        if version not in templates or templates[version].read_bytes() != data:
            backups[backup_name(path, data)] = (path, data)
        if path != destination:
            obsolete.append(path)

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
    if checked(destination) != canonical:
        writes[destination] = canonical

    for path, (original, data) in backups.items():
        print(f"Preservar {original.name!r} como {path.name!r}")
        if not dry and not path.exists():
            os.link(original, path)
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


def configure(root, files, template, selected, scaffold, dry):
    # Serialize competing installers without adding a lockfile to the checkout.
    fd = os.open(root, os.O_RDONLY)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        for path in scaffold:
            rel = path.relative_to(template)
            if not (root / rel).exists():
                files[rel] = path
        rows = components(files, runpy.run_path(str(BINS / "code-check")))
        if not rows and selected in {"docs", "runbooks", "automation", "react"}:
            rows.append({"path": ".", "profiles": [selected], "evidence": [".ls-lint.yml"],
                         "checks": [], "omitted": []})
        if not rows:
            print("[INFORMAÇÃO] Nenhuma verificação de CI aplicável.")
            return
        print(f"[INFORMAÇÃO] CI GitHub em {str(root)!r}. Verificador global: ls-lint.")
        for row in rows:
            print(json.dumps(row, ensure_ascii=True))
        deploy(root, rows, dry)
    finally:
        os.close(fd)
