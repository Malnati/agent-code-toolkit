"""Validate workspace paths and stage bounded copies for local analyzers."""

import os
import stat
from pathlib import Path

MAX_FILE = 2 * 1024 * 1024
MAX_TOTAL = 32 * 1024 * 1024
MAX_FILES = 2000
IGNORED = {".git", ".venv", "venv", "node_modules", "build", "dist", "__pycache__",
           ".tox", ".mypy_cache", ".ruff_cache", ".pytest_cache", ".report"}


class ScanError(Exception):
    """An actionable error that is safe to return to a client."""


def resolve(root: Path, value: str) -> Path:
    candidate = Path(value)
    if ".." in candidate.parts:
        raise ScanError("Caminho fora do workspace autorizado.")
    candidate = candidate if candidate.is_absolute() else root / candidate
    try:
        result = candidate.resolve(strict=True)
    except (RuntimeError, OSError, ValueError):
        raise ScanError("Caminho inexistente ou inacessível.") from None
    if not result.is_relative_to(root):
        raise ScanError("Caminho fora do workspace autorizado.")
    return result


def read(root: Path, source: Path) -> bytes:
    # Walk from the trusted root with descriptors to reject symlink swaps.
    parts = source.relative_to(root).parts
    if not parts:
        raise ScanError("O alvo precisa ser um arquivo regular.")
    directory_flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    try:
        parent = os.open(root, directory_flags)
        try:
            for part in parts[:-1]:
                child = os.open(part, directory_flags, dir_fd=parent)
                os.close(parent)
                parent = child
            fd = os.open(parts[-1], os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=parent)
            with os.fdopen(fd, "rb") as handle:
                if not stat.S_ISREG(os.fstat(handle.fileno()).st_mode):
                    raise ScanError("O alvo precisa ser um arquivo regular.")
                data = handle.read(MAX_FILE + 1)
        finally:
            os.close(parent)
    except OSError:
        raise ScanError("Arquivo inacessível ou alterado durante a leitura.") from None
    if len(data) > MAX_FILE:
        raise ScanError("Arquivo excede o limite de análise.")
    return data


def source_paths(target: Path, on_error):
    visited = 0
    for current, directories, files in os.walk(target, onerror=on_error):
        visited += len(directories) + len(files)
        if visited > 50_000:
            raise ScanError("O projeto excede o limite de entradas.")
        directories[:] = sorted(
            name for name in directories
            if name not in IGNORED and not (Path(current) / name).is_symlink()
        )
        for name in sorted(files):
            path = Path(current) / name
            if path.is_symlink():
                continue
            if path.suffix in {".py", ".pyi"} or name in {"pyproject.toml", "uv.lock", "requirements.txt"}:
                yield path


def stage(root: Path, target: Path, destination: Path) -> None:
    def inaccessible(_):
        raise ScanError("Diretório inacessível durante a análise.")

    total = 0
    paths = [target] if target.is_file() else source_paths(target, inaccessible)
    for count, source in enumerate(paths, 1):
        data = read(root, source)
        total += len(data)
        if count > MAX_FILES or total > MAX_TOTAL:
            raise ScanError("O projeto excede o limite de análise.")
        output = destination / source.relative_to(root)
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_bytes(data)
