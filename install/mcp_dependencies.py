"""Materialize only the dependency actions included in an approved MCP plan."""
from __future__ import annotations

import hashlib
import json
import os
import platform
import re
import shutil
import signal
import subprocess
import sys
import tarfile
import tempfile
import tomllib
from pathlib import Path
from urllib.parse import urlsplit
from zipfile import ZipFile

BUILD_REQUIRES = (
    "setuptools==80.9.0 --hash=sha256:062d34222ad13e0cc312a4c02d73f059e86a4acbfbdea8f8f76b28c99f306922",
    "wheel==0.45.1 --hash=sha256:708e7481cc80179af0e556bbf0cc00b8444c7321e2700b8d8580231d13017248",
)
HEX = re.compile(r"[0-9a-f]{64}")
UPSTREAM = {"ast-grep": "ast-grep/ast-grep-mcp", "serena": "oraios/serena"}
ASSET = {"darwin-arm64": "aarch64-apple-darwin", "darwin-amd64": "x86_64-apple-darwin",
         "linux-arm64": "aarch64-unknown-linux-gnu", "linux-amd64": "x86_64-unknown-linux-gnu"}
ENV = ("HOME", "PATH", "TMPDIR", "LANG", "LC_ALL", "XDG_RUNTIME_DIR", "XDG_CONFIG_HOME")


class DependencyError(ValueError):
    pass


def fingerprint(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def requirements(toolkit, server):
    rows = {row["name"]: row for row in json.loads(
        (toolkit / "manifest/sources.lock").read_text())["pinned_third_party"]}
    os_name = platform.system().lower()
    arch = {"aarch64": "arm64", "x86_64": "amd64"}.get(platform.machine(), platform.machine())
    host = f"{os_name}-{arch}"
    row = rows["ast-grep-mcp" if server == "ast-grep" else "serena"]
    origin = UPSTREAM[server]
    if row["url"] != f"https://github.com/{origin}" or not re.fullmatch(r"[0-9a-f]{40}", row["commit"]):
        raise DependencyError("Origem do MCP recusada. Próximo passo: restaure o manifesto do toolkit.")
    inputs = [{"name": "source.tar.gz", "sha256": row["archive_sha256"], "url":
               f"https://codeload.github.com/{origin}/tar.gz/{row['commit']}"}]
    if server == "ast-grep" and host in ASSET:
        binary = rows["ast-grep"]
        if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", binary["version"]):
            raise DependencyError("Versão do ast-grep inválida. Próximo passo: restaure o manifesto.")
        inputs.append({"name": "ast-grep.zip", "sha256": binary["assets"][host], "url":
                       f"https://github.com/ast-grep/ast-grep/releases/download/{binary['version']}/app-{ASSET[host]}.zip"})
    if any(not HEX.fullmatch(item["sha256"]) for item in inputs):
        raise DependencyError("Hash de dependência inválido. Próximo passo: restaure o manifesto.")
    return {"schema_version": 1, "server": server, "platform": host, "python": "3.13", "commit": row["commit"],
            "files": inputs, "lock": "uv.lock do commit, sem resolver novas versões",
            "build_requires": list(BUILD_REQUIRES) if server == "serena" else []}


def plan_action(toolkit, server, profile):
    if profile is None:
        return requirements(toolkit, server)
    return {"server": server, "image": profile["image"], "runtime": "Podman rootless"}


def location(prefix, action):
    return prefix / "share/agent-code-toolkit/state/mcp-dependencies" / action["server"] / fingerprint(action)


def ready(path, server):
    """Check the published marker and the entrypoints, without executing anything."""
    runtime = path / "venv/bin/python"
    entry = path / ("source/main.py" if server == "ast-grep" else "source/src/serena/cli.py")
    try:
        return ((path / "ready").read_text().strip() == path.name and runtime.is_file()
                and os.access(runtime, os.X_OK) and entry.is_file()
                and (server != "ast-grep" or os.access(path / "bin/ast-grep", os.X_OK)))
    except OSError:
        return False


def run_step(command, *, cwd=None, env=None, capture=False, timeout=300):
    try:
        return subprocess.run(command, cwd=cwd, env=env, stdin=subprocess.DEVNULL,
                              stdout=subprocess.PIPE if capture else subprocess.DEVNULL,
                              stderr=subprocess.DEVNULL, text=True, check=False, timeout=timeout)
    except (OSError, subprocess.SubprocessError):
        raise DependencyError("Pré-requisito não respondeu. Próximo passo: confira a ferramenta local e repita o plano.") from None


def image_ready(image, *, allow_pull):
    registry = image.split("/", 1)[0]
    if "." not in registry and ":" not in registry and registry != "localhost":
        raise DependencyError("Registro sem host explícito. Próximo passo: informe uma referência OCI completa por digest.")
    podman = shutil.which("podman")
    if not podman:
        raise DependencyError("Podman ausente. Próximo passo: disponibilize Podman rootless e repita.")
    env = {k: os.environ[k] for k in ENV if k in os.environ}
    result = run_step([podman, "info", "--format", "{{.Host.Security.Rootless}}"], env=env, capture=True, timeout=15)
    if result.returncode or result.stdout.strip() != "true":
        raise DependencyError("Podman rootless indisponível. Próximo passo: confira podman info e repita.")
    exists = [podman, "image", "exists", image]
    status = run_step(exists, env=env, timeout=15).returncode
    if status == 0:
        return
    if status != 1 or not allow_pull:
        raise DependencyError("Imagem não confirmada localmente. Próximo passo: pré-carregue o digest aprovado e repita.")
    if run_step([podman, "pull", "--tls-verify=true", image], env=env).returncode or (
        run_step(exists, env=env, timeout=15).returncode
    ):
        raise DependencyError("Imagem aprovada não foi obtida. Próximo passo: confira acesso ao registro ou pré-carregue o digest.")


def fetch(item, target, local, env):
    if local is None:
        curl = shutil.which("curl")
        if not curl or run_step([curl, "-q", "--fail", "--silent", "--location", "--proto", "=https",
                                 "--proto-redir", "=https", "--max-time", "100", "--max-filesize",
                                 str(64 << 20), "--output", str(target), item["url"]], env=env).returncode:
            raise DependencyError("Download não concluído. Próximo passo: confira a origem ou forneça arquivos com --deps-dir.")
    else:
        source = local / item["name"]
        if source.is_symlink() or not source.is_file() or source.stat().st_size > 64 << 20:
            raise DependencyError("Arquivo local ausente ou inválido. Próximo passo: confira os nomes e hashes no plano.")
        shutil.copyfile(source, target)
    with target.open("rb") as stream:
        valid = target.stat().st_size <= 64 << 20 and hashlib.file_digest(stream, "sha256").hexdigest() == item["sha256"]
    if not valid:
        raise DependencyError("SHA-256 do arquivo diverge. Próximo passo: descarte o arquivo e obtenha a origem pinada.")


def unpack_source(archive, destination):
    with tarfile.open(archive, "r:gz") as bundle:
        members = bundle.getmembers()
        roots = {m.name.split("/", 1)[0] for m in members}
        if len(roots) != 1 or next(iter(roots)) in ("", ".", "..") or any(
            m.name.startswith("/") or ".." in m.name.split("/") or not (m.isdir() or m.isfile())
            for m in members
        ) or len(members) > 20_000 or sum(m.size for m in members) > 128 << 20:
            raise DependencyError("Arquivo de origem inseguro. Próximo passo: obtenha novamente o arquivo oficial.")
        bundle.extractall(destination.parent, members=members, filter="data")
        (destination.parent / next(iter(roots))).rename(destination)


def validate_lock(path, allow_source):
    for row in tomllib.loads(path.read_text())["package"]:
        source = row["source"]
        if source in ({"virtual": "."}, {"editable": "."}):
            continue
        if source != {"registry": "https://pypi.org/simple"}:
            raise DependencyError("Lock contém fonte não autorizada. Próximo passo: revise as origens do pacote.")
        if not row.get("wheels") and row["name"] not in allow_source:
            raise DependencyError("Lock exige compilação não aprovada. Próximo passo: obtenha wheels verificadas.")
        for item in (*row.get("wheels", ()), *([row["sdist"]] if "sdist" in row else [])):
            url = urlsplit(item["url"])
            if (url.scheme != "https" or url.netloc != "files.pythonhosted.org"
                or not re.fullmatch(r"sha256:[0-9a-f]{64}", item["hash"])):
                raise DependencyError("Artefato sem origem ou hash autorizado. Próximo passo: revise o lock oficial.")


def install_server(prefix, action, local):
    server = action["server"]
    target = location(prefix, action)
    if target.resolve() != target or (target.exists() and not ready(target, server)):
        raise DependencyError("Runtime local protegido ou incompleto. Próximo passo: revise o prefixo ou use um prefixo novo.")
    if ready(target, server):
        return
    uv, python = shutil.which("uv"), shutil.which("python3.13")
    if not uv or not python or action["platform"] not in ASSET:
        raise DependencyError("Ambiente MCP incompatível. Próximo passo: disponibilize uv, Python 3.13 e plataforma suportada.")
    target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    env = {k: os.environ[k] for k in ENV if k in os.environ}
    env.update(UV_NO_PROGRESS="1", UV_NO_PYTHON_DOWNLOADS="1", UV_CACHE_DIR=str(
        local / "uv-cache" if local else target.parent / "uv-cache"))
    env["UV_LINK_MODE"] = "copy"
    if local:
        for value in (local / server, local / "uv-cache"):
            if value.resolve() != value or not value.is_dir():
                raise DependencyError("Árvore local incompleta. Próximo passo: forneça a pasta do servidor e o cache uv sem links.")
    with tempfile.TemporaryDirectory(prefix=".prepare-", dir=target.parent) as temp:
        stage = Path(temp)
        for item in action["files"]:
            fetch(item, stage / item["name"], local / server if local else None, env)
        source = stage / "source"
        unpack_source(stage / "source.tar.gz", source)
        validate_lock(source / "uv.lock", {"proxy-tools"} if server == "serena" else set())
        if server == "ast-grep":
            (stage / "bin").mkdir()
            with ZipFile(stage / "ast-grep.zip") as archive:
                binary = stage / "bin/ast-grep"
                member = archive.getinfo("ast-grep")
                if member.file_size > 64 << 20:
                    raise DependencyError("Binário excede o limite. Próximo passo: confira o arquivo pinado.")
                binary.write_bytes(archive.read(member))
                binary.chmod(0o700)
        venv = stage / "venv"
        env["UV_PROJECT_ENVIRONMENT"] = str(venv)
        flags = ["--no-config", "--no-python-downloads", *(["--offline"] if local else [])]
        cmd = [uv, "venv", *flags, "--relocatable", "--python", python, str(venv)]
        if run_step(cmd, cwd=source, env=env).returncode:
            raise DependencyError("Ambiente Python não criado. Próximo passo: confira Python 3.13 e o prefixo.")
        build = ["--no-build"]
        if action["build_requires"]:
            lock = stage / "build-requires.txt"
            lock.write_text("\n".join(action["build_requires"]) + "\n")
            cmd = [uv, "pip", "install", *flags, "--require-hashes", "--only-binary", ":all:",
                   "--python", str(venv / "bin/python"), "-r", str(lock)]
            if run_step(cmd, cwd=source, env=env).returncode:
                raise DependencyError("Preparação de wheels falhou. Próximo passo: confira Python e o cache aprovado.")
            build = ["--no-build-isolation", "--inexact"]
        cmd = [uv, "sync", *flags, *build, "--frozen", "--no-default-groups", "--no-install-project",
               "--python", python]
        if run_step(cmd, cwd=source, env=env).returncode:
            raise DependencyError("Dependências do MCP não instaladas. Próximo passo: confira as wheels e o lock aprovado.")
        for item in action["files"]:
            (stage / item["name"]).unlink()
        (stage / "ready").write_text(target.name + "\n")
        try:
            stage.rename(target)
        except OSError:
            if not ready(target, server):
                raise


def launch_server(prefix, action, context):
    server = action["server"]
    path = location(prefix, action)
    if path.resolve() != path or not ready(path, server):
        raise DependencyError("Dependências do MCP não preparadas. Próximo passo: gere o plano com --dry-run e aprove o SHA-256.")
    python = path / "venv/bin/python"
    env = {k: os.environ[k] for k in (*ENV, "SERENA_HOME") if k in os.environ}
    env.update(UV_OFFLINE="1", UV_NO_PYTHON_DOWNLOADS="1", UV_NO_CONFIG="1",
               npm_config_offline="true", PIP_NO_INDEX="1")
    args = [str(python), "-I", "-B"]
    if server == "ast-grep":
        env["PATH"] = f'{path / "bin"}{os.pathsep}{env.get("PATH", os.defpath)}'
        args += [str(path / "source/main.py")]
    else:
        args += ["-c", "import sys; sys.path.insert(0, sys.argv.pop(1));"
                 "from serena.cli import top_level; top_level()", str(path / "source/src"),
                 "start-mcp-server", "--context", context, "--project-from-cwd",
                 "--enable-gui-log-window", "false",
                 "--enable-web-dashboard", "false", "--open-web-dashboard", "false"]
    child = subprocess.Popen(args, stdin=sys.stdin, stdout=sys.stdout, stderr=subprocess.DEVNULL,
                             env=env, start_new_session=True)
    def forward(signum, _frame):
        try:
            os.killpg(child.pid, signum)
        except ProcessLookupError:
            pass
    previous = signal.signal(signal.SIGTERM, forward)
    try:
        if child.wait() != 0:
            raise DependencyError("Servidor MCP não concluiu a sessão. Próximo passo: confira o runtime e a configuração do projeto.")
    finally:
        signal.signal(signal.SIGTERM, previous)
        if child.poll() is None:
            forward(signal.SIGKILL, None)
            child.wait(timeout=5)
