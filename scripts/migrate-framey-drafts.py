"""Preview and apply the Framey draft naming policy without staging Git changes."""

from __future__ import annotations

import argparse
import fcntl
import hashlib
import os
import posixpath
import re
import shutil
import stat
import subprocess
import sys
import tempfile
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import unquote_to_bytes

DRAFTS = Path("docs/team/draft")
POLICY_PATH = Path(".ls-lint.yml")
POLICY = b"""ls:
  docs/team/draft:
    .md: kebab-case
    .html: kebab-case
ignore:
  - .git
  - docs/team/draft/README.md
"""
DOCUMENTS = {".md", ".html"}
REFERENCE = re.compile(rb"""[^\s"'<>()[\]{}#?\x60|]+?\.(?:md|html)(?![\w.-])""")
SCHEME = re.compile(rb"[A-Za-z][A-Za-z0-9+.-]*:")


class MigrationError(Exception):
    """A concise, operator-facing intervention failure."""


@dataclass(frozen=True)
class File:
    content: bytes
    mode: int


@dataclass(frozen=True)
class Plan:
    before: dict[Path, File]
    index: File
    renames: dict[Path, Path]
    changes: dict[Path, File | None]
    digest: str


def checked_path(root: Path, relative: Path) -> Path:
    path = root / relative
    if not path.is_relative_to(root) or ".." in relative.parts or path.resolve() != path:
        raise MigrationError("Foi encontrado um link simbólico ou caminho fora do checkout.")
    return path


def read_file(path: Path) -> File:
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode):
        raise MigrationError("Foi encontrado um item que não é um arquivo regular.")
    return File(path.read_bytes(), stat.S_IMODE(info.st_mode))


def fail_walk(error: OSError) -> None:
    raise error


def inventory(root: Path) -> tuple[dict[Path, File], File]:
    git_dir = checked_path(root, Path(".git"))
    drafts = checked_path(root, DRAFTS)
    if not git_dir.is_dir() or not drafts.is_dir():
        raise MigrationError("O diretório informado precisa ser a raiz do checkout Framey.")
    index_path = checked_path(root, Path(".git/index"))
    index = read_file(index_path)
    paths = set()
    for directory, children, names in root.walk(on_error=fail_walk):
        if directory == root and ".git" in children:
            children.remove(".git")
        paths.update((directory / name).relative_to(root) for name in names)

    files = {}
    for relative in sorted(paths):
        path = checked_path(root, relative)
        if path.exists():
            files[relative] = read_file(path)
    if read_file(index_path) != index:
        raise MigrationError("O índice Git mudou durante a leitura.")
    return files, index


def rewrite(content: bytes, source: Path, renames: dict[Path, Path]) -> bytes:
    def replace(match: re.Match[bytes]) -> bytes:
        original = match[0]
        decoded = unquote_to_bytes(original).replace(rb"\_", b"_")
        if decoded.startswith(b"//") or SCHEME.match(decoded):
            return original
        target = os.fsdecode(decoded)
        base = "" if target.startswith("/") else source.parent.as_posix()
        relative = Path(posixpath.normpath(posixpath.join(base, target.lstrip("/"))))
        destination = renames.get(relative)
        if destination is None:
            return original
        prefix = original.rpartition(b"/")[0] + b"/" if b"/" in original else b""
        return prefix + os.fsencode(destination.name)

    return REFERENCE.sub(replace, content)


def make_plan(root: Path) -> Plan:
    before, index = inventory(root)
    renames = {
        path: path.with_name(path.name.replace("_", "-"))
        for path in before if path.is_relative_to(DRAFTS) and path.suffix in DOCUMENTS
        and "_" in path.name
    }
    destinations = set(renames.values())
    if len(destinations) != len(renames) or any((root / path).exists() for path in destinations):
        raise MigrationError("Foi detectada uma colisão de destino.")
    policy = before.get(POLICY_PATH)
    if policy is not None and policy.content != POLICY:
        raise MigrationError("A política existente difere da política aprovada.")

    changes: dict[Path, File | None] = {}
    if policy is None:
        changes[POLICY_PATH] = File(POLICY, 0o644)
    if renames:
        for path, original in before.items():
            content = rewrite(original.content, path, renames)
            if content != original.content and (
                not path.is_relative_to(DRAFTS) or path.suffix not in DOCUMENTS
            ):
                raise MigrationError("Uma referência local exige editar um arquivo fora do escopo.")
            if path in renames:
                changes[path] = None
                changes[renames[path]] = File(content, original.mode)
            elif content != original.content:
                changes[path] = File(content, original.mode)

    digest = hashlib.sha256()
    entries = [(".", File(os.fsencode(root), 0)), (".git/index", index)]
    entries.extend((path.as_posix(), file) for path, file in before.items())
    for name, file in entries:
        digest.update(os.fsencode(name) + b"\0" + str(file.mode).encode() + b"\0")
        digest.update(hashlib.sha256(file.content).digest())
    return Plan(before, index, renames, changes, digest.hexdigest())


def stage(path: Path, file: File) -> None:
    path.write_bytes(file.content)
    path.chmod(file.mode)


@contextmanager
def migration_lock(root: Path) -> Iterator[None]:
    git_dir = checked_path(root, Path(".git"))
    descriptor = os.open(git_dir, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        try:
            fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise MigrationError("Já há outra migração em andamento. Aguarde a conclusão.") from None
        yield
    finally:
        os.close(descriptor)


def apply(root: Path, digest: str, check: Callable[[Path], None]) -> Plan:
    with migration_lock(root):
        return apply_locked(root, digest, check)


def apply_locked(root: Path, digest: str, check: Callable[[Path], None]) -> Plan:
    plan = make_plan(root)
    if plan.digest != digest:
        raise MigrationError("O checkout mudou desde a prévia. Gere uma nova prévia.")
    if not plan.changes:
        check(root)
        return plan

    expected = dict(plan.before)
    scratch = Path(tempfile.mkdtemp(prefix="framey-mantis-", dir=root / ".git"))
    backups = {}
    prepared = {}
    applied = []
    keep_backups = False
    try:
        for number, (relative, file) in enumerate(plan.changes.items()):
            if relative in plan.before:
                backup = scratch / f"{number}.before"
                stage(backup, plan.before[relative])
                backups[relative] = backup
            if file is None:
                del expected[relative]
            else:
                output = scratch / f"{number}.after"
                stage(output, file)
                prepared[relative] = output
                expected[relative] = file
        if make_plan(root).digest != digest:
            raise MigrationError("O checkout mudou desde a prévia. Gere uma nova prévia.")

        for relative, file in plan.changes.items():
            path = checked_path(root, relative)
            if relative in backups and read_file(path) != plan.before[relative]:
                raise MigrationError("Um rascunho mudou durante a aplicação.")
            if file is None:
                path.unlink()
            elif relative in backups:
                prepared[relative].replace(path)
            else:
                path.hardlink_to(prepared[relative])
            applied.append(relative)

        check(root)
        actual, index = inventory(root)
        if (actual, index) != (expected, plan.index):
            raise MigrationError("A verificação encontrou alterações além da política e dos rascunhos previstos.")
        if any(rewrite(file.content, path, plan.renames) != file.content for path, file in actual.items()):
            raise MigrationError("A verificação encontrou nomes ou referências pendentes.")
    except BaseException as failure:
        for relative in reversed(applied):
            try:
                path = checked_path(root, relative)
                if relative in backups:
                    backups[relative].replace(path)
                else:
                    path.unlink()
            except (OSError, MigrationError):
                keep_backups = True
        if keep_backups:
            raise MigrationError(
                f"Restauração incompleta. Preserve o diretório de recuperação {scratch}."
            ) from None
        if applied:
            reason = str(failure) if isinstance(failure, MigrationError) else "A gravação ou validação falhou."
            raise MigrationError(f"{reason} Os arquivos afetados foram restaurados.") from None
        raise
    finally:
        if not keep_backups:
            shutil.rmtree(scratch)
    return plan


def code_check(root: Path) -> None:
    checker = Path(__file__).resolve().parents[1] / "bin/code-check"
    # Use the project interpreter and the code-check shipped with this revision.
    result = subprocess.run(
        [sys.executable, str(checker), str(root)], cwd=root, stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=310, check=False,
    )
    if result.returncode:
        raise MigrationError("code-check falhou. Confira o ls-lint e a política dos rascunhos.")
    print("[INFORMAÇÃO] code-check aprovado no checkout Framey. Próximo passo: confira o resumo da migração.")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("checkout", type=Path)
    parser.add_argument("--apply", metavar="SHA256", help="Aplique somente a prévia indicada.")
    args = parser.parse_args()
    try:
        root = args.checkout.absolute()
        if root.resolve(strict=True) != root:
            raise MigrationError("Informe o caminho físico do checkout, sem links simbólicos.")
        if args.apply is None:
            plan = make_plan(root)
            print(f"[INFORMAÇÃO] Prévia {plan.digest} com {len(plan.renames)} renomes "
                  f"e {len(plan.changes)} caminhos afetados. Próximo passo: revise os renomes.")
            for old, new in plan.renames.items():
                print(f"[INFORMAÇÃO] {old.as_posix()!r} → {new.as_posix()!r}. Próximo passo: confira o destino.")
        else:
            plan = apply(root, args.apply, code_check)
            print(f"[INFORMAÇÃO] {len(plan.renames)} renomes. Índice Git preservado. "
                  "Referências e escopo verificados. Próximo passo: revise as mudanças no checkout.")
    except MigrationError as exc:
        print(f"[ERRO] {exc} Próximo passo: confira o checkout e a prévia antes de repetir.", file=sys.stderr)
        return 1
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError):
        print("[ERRO] Operação incompleta. Próximo passo: confira permissões, Git e code-check.",
              file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
