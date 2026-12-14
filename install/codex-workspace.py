"""Manage the Codex workspace root and check a directory without editing it."""


from __future__ import annotations
import json
import os
import re
import stat
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from urllib.parse import urlsplit

SLUG = re.compile(r"[A-Za-z0-9][A-Za-z0-9-]{0,38}/[A-Za-z0-9_.-]{1,100}")
RULE = re.compile(r"(?:ls-lint|ruff|ast-grep|prettier)(?::[A-Za-z0-9_-]{1,80})?")
GIT_ENV = {
    "PATH": os.defpath, "LC_ALL": "C", "GIT_CONFIG_NOSYSTEM": "1",
    "GIT_CONFIG_GLOBAL": os.devnull, "GIT_OPTIONAL_LOCKS": "0",
}


class WorkspaceError(Exception):
    """An operator-facing diagnostic with an actionable summary."""


def report(level: str, summary: str, action: str) -> None:
    print(f"[{level}] {summary} Próximo passo: {action}.")


def config_path(prefix: Path) -> Path:
    return prefix / "share/agent-code-toolkit/state/workspace-root"


def read_root(config: Path) -> str:
    if config.resolve() != config:
        raise OSError("workspace configuration link")
    if not config.exists():
        return ""
    if not config.is_file():
        raise OSError("workspace configuration type")
    with config.open(encoding="utf-8") as stream:
        value = stream.read(4097)
    if len(value) > 4096 or not value.endswith("\n") or value.count("\n") != 1:
        raise OSError("workspace configuration format")
    return value.removesuffix("\n")


def checked_root(value: str) -> Path:
    root = Path(value)
    if not root.is_absolute() or any(ord(char) < 32 for char in value):
        raise WorkspaceError("Raiz de workspaces inválida.", "informe um diretório absoluto com --workspace-root")
    if not root.is_dir() or not os.access(root, os.R_OK | os.X_OK):
        raise WorkspaceError("Raiz de workspaces inexistente ou inacessível.",
                             "confira o diretório e o acesso da conta-alvo")
    return root.resolve(strict=True)


def configure(prefix: Path, requested: str, mode: str) -> int:
    config = config_path(prefix)
    try:
        previous = read_root(config)
        value = requested or previous
        if not value:
            report("INFORMAÇÃO", "Raiz de workspaces ainda sem configuração.",
                   "informe --workspace-root para habilitar a validação")
            return 0
        if mode == "plan":
            if not Path(value).is_absolute() or any(ord(char) < 32 for char in value):
                raise WorkspaceError("Raiz de workspaces inválida.",
                                     "informe um diretório absoluto com --workspace-root")
            root = Path(value)
        else:
            root = checked_root(value)
        if mode == "save" and requested:
            config.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.TemporaryDirectory(prefix=".workspace-root-", dir=config.parent) as directory:
                staged = Path(directory) / config.name
                staged.write_text(str(root) + "\n", encoding="utf-8")
                staged.chmod(0o600)
                staged.replace(config)
        report("INFORMAÇÃO", f"Raiz de workspaces {str(root)!r}.",
               "revise a raiz no plano e aplique como administrador" if mode == "plan"
               else "use toolkit-doctor --workspace para conferir um checkout")
        return 0
    except WorkspaceError as error:
        report("ERRO", *error.args)
    except (OSError, RuntimeError, ValueError):
        report("ERRO", "Configuração da raiz indisponível.", "confira o arquivo gerenciado e as permissões do prefixo")
    return 2


def origin_slug(raw: bytes) -> str | None:
    values = raw.removesuffix(b"\0").split(b"\0")
    if len(values) != 1:
        return None
    try:
        origin = values[0].decode("utf-8")
        scp = re.fullmatch(r"git@github\.com:([^\s]+)", origin, flags=re.IGNORECASE)
        if scp:
            slug = scp[1]
        else:
            url = urlsplit(origin)
            if (url.scheme not in {"https", "http", "ssh", "git"} or url.hostname != "github.com"
                    or url.query or url.fragment or any(char.isspace() for char in origin)):
                return None
            slug = url.path.removeprefix("/")
        slug = slug.removesuffix("/").removesuffix(".git")
    except ValueError:
        return None
    if SLUG.fullmatch(slug) and slug.split("/")[1] not in {".", ".."}:
        return slug
    return None


def git_read(checkout: Path, *args: str, deadline: float, limit: int = 8192) -> bytes | None:
    left = deadline - time.monotonic()
    if left <= 0:
        raise TimeoutError
    command = ["/usr/bin/git", "-c", "core.fsmonitor=false", "-C", str(checkout), *args]
    result = subprocess.run(  # noqa: S603
        command, cwd="/", env=GIT_ENV, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL, timeout=min(left, 3), check=False,
    )
    if result.returncode == 0 and len(result.stdout) <= limit:
        return result.stdout
    return None


def find_checkout(root: Path, slug: str) -> tuple[Path, str, bool]:
    deadline = time.monotonic() + 10
    exact, candidates = [], []
    unknown = False
    repo = slug.split("/")[1].lower()
    for checkout in root.iterdir():
        marker = checkout / ".git"
        if checkout.is_symlink() or not checkout.is_dir() or not marker.exists():
            continue
        if marker.is_symlink() or git_read(
            checkout, "rev-parse", "--show-toplevel", deadline=deadline,
        ) != os.fsencode(checkout) + b"\n":
            unknown |= checkout.name.lower() == repo
            continue
        origin = git_read(checkout, "config", "--local", "--no-includes", "--null",
                          "--get-all", "remote.origin.url", deadline=deadline)
        canonical = origin_slug(origin) if origin else None
        if canonical is None:
            unknown |= checkout.name.lower() == repo
        elif canonical.lower() == slug.lower():
            exact.append((checkout, canonical, False))
        elif canonical.split("/")[1].lower() == repo:
            candidates.append((checkout, canonical, True))
    if len(exact) == 1:
        return exact[0]
    if not exact and len(candidates) == 1 and not unknown:
        return candidates[0]
    raise WorkspaceError("Identidade do checkout ausente ou ambígua.",
                         "informe o slug correto de organização/repo e confirme o remoto origin")


def inventory(checkout: Path, canonical: str, operand: str) -> list[str]:
    relative = Path(operand)
    link = WorkspaceError("Link simbólico na área de validação.", "use um diretório com arquivos regulares")
    outside = WorkspaceError("Caminho fora do checkout autorizado.",
                             "informe um diretório relativo dentro do checkout")
    if relative.is_absolute() or {"..", ".git"}.intersection(relative.parts):
        raise outside
    target = checkout
    for part in relative.parts:
        target /= part
        if target.is_symlink():
            raise link
    if not target.is_dir():
        raise WorkspaceError(
            f"Diretório solicitado indisponível em {canonical}: {operand!r}.",
            "confira o caminho relativo dentro do checkout localizado",
        )
    policy = checkout / ".ls-lint.yml"
    if policy.is_symlink():
        raise link
    if not policy.is_file():
        raise WorkspaceError("Política MANTIS .ls-lint.yml ausente na raiz Git.",
                             "abra uma sessão no checkout autorizado e configure a política")
    files = []
    pending = [target]
    deadline = time.monotonic() + 10
    while pending:
        for item in pending.pop().iterdir():
            if time.monotonic() >= deadline:
                raise TimeoutError
            if item == checkout / ".git":
                continue
            if item.is_symlink():
                raise link
            if item.name == ".git":
                raise outside
            mode = item.lstat().st_mode
            if stat.S_ISDIR(mode):
                pending.append(item)
            elif stat.S_ISREG(mode):
                files.append(item.relative_to(checkout).as_posix())
            else:
                raise WorkspaceError("Arquivo não regular na área de validação.", "use um diretório com arquivos regulares")
    if not files:
        raise WorkspaceError("Diretório solicitado vazio.", "indique um diretório que contenha os arquivos a validar")
    return sorted(files)


def check(prefix: Path, checkout: Path, files: list[str]) -> list[str]:
    failure = WorkspaceError("Falha do validador MANTIS.",
                             "confira as ferramentas e a política no checkout autorizado e repita o diagnóstico")
    executable = prefix / "bin/code-check"
    try:
        result = subprocess.run(  # noqa: S603
            [str(executable), "--hook-stdin", str(checkout)], cwd=prefix / "bin",
            env={"PATH": f"{executable.parent}{os.pathsep}/usr/local/bin:/usr/bin:/bin"},
            input=json.dumps(files).encode(), stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            timeout=15, check=False,
        )
        if result.returncode == 0 and not result.stdout:
            return []
        if result.returncode != 1:
            raise failure
        diagnostics = []
        allowed = set(files)
        for line in result.stdout.decode().splitlines():
            rule, _, filename = line.partition(" ")
            if not RULE.fullmatch(rule) or filename not in allowed:
                raise failure
            diagnostics.append(f"{rule} ({json.dumps(filename, ensure_ascii=True)})")
        if diagnostics:
            return diagnostics
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        raise failure from error
    raise failure


def validate(prefix: Path, slug: str, operand: str) -> int:
    try:
        if not SLUG.fullmatch(slug) or not operand or any(ord(char) < 32 for char in operand):
            raise WorkspaceError("Argumentos do diagnóstico inválidos.",
                                 "use --workspace organização/repo --path diretório-relativo")
        value = read_root(config_path(prefix))
        if not value:
            raise WorkspaceError("Raiz de workspaces ainda sem configuração.",
                                 "peça ao operador um upgrade com --workspace-root")
        checkout, canonical, candidate = find_checkout(checked_root(value), slug)
        identity = f"candidato {canonical}" if candidate else canonical
        files = inventory(checkout, canonical, operand)
        diagnostics = check(prefix, checkout, files)
        if diagnostics:
            report("AVISO", f"MANTIS em {identity}, {operand!r}: " + ", ".join(diagnostics) + ".",
                   "retome em uma sessão aberta no checkout autorizado, corrija os caminhos indicados e repita o diagnóstico")
            return 1
        report("INFORMAÇÃO", f"MANTIS em {identity}, {operand!r}: validado, sem alterações necessárias.",
               f"use o slug {canonical} nas próximas consultas")
        return 0
    except WorkspaceError as error:
        report("ERRO", *error.args)
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError):
        report("ERRO", "Validação do workspace indisponível.",
               "confira a raiz configurada, o acesso ao checkout e o slug correto")
    return 2


def main(args: list[str]) -> int:
    if len(args) == 5 and args[1] == "--workspace" and args[3] == "--path":
        return validate(Path(args[0]), args[2], args[4])
    if len(args) == 4 and args[1] == "--configure" and args[2] in {"plan", "check", "save"}:
        return configure(Path(args[0]), args[3], args[2])
    report("ERRO", "Argumentos do diagnóstico inválidos.", "use toolkit-doctor --workspace organização/repo --path diretório-relativo")
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
