"""Resolve the Orca executable accepted by the restricted shell."""

import os
import re
import shlex
import shutil
import stat
from pathlib import Path

RESTRICTED_META = re.compile(r"[\x00-\x1f\x60\x7f$\\<>|&;()*?\[\]{}~#!]")
MANAGED_LAUNCHER = ".orca/cli/bin/orca"
NODE_PATH = re.compile(r"runtimes/node-[0-9a-f]{64}/bin/node")
ENTRYPOINT_PATH = re.compile(r"orcad-[0-9]+\.[0-9]+\.[0-9]+\+[0-9a-f]{12}/out/cli/index\.js")
EXEC_LINE = re.compile(r'''exec '([^']+)' '([^']+)' "\$@"''')


def _owned_path(path: Path, private: Path) -> bool:
    if path.resolve(strict=True) != path:
        return False
    info = path.stat()
    if not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid():
        return False
    for parent in path.parents:
        info = parent.stat()
        if info.st_uid != os.geteuid():
            return False
        if parent == private:
            # Orca installs some inner artifacts with group or other write bits.
            # The managed tree's private boundary prevents access to those paths.
            return not info.st_mode & 0o077
    return False


def _managed_launcher(launcher: Path, home: Path, search_path: str) -> bool:
    # The launcher uses /usr/bin/env sh. Require the system shell in the caller's PATH.
    if shutil.which("sh", path=search_path) not in {"/usr/bin/sh", "/bin/sh"}:
        return False
    orca = home / ".orca"
    remote = home / ".orca-remote"
    if not _owned_path(launcher, orca) or launcher.stat().st_mode & 0o022:
        return False
    with launcher.open("rb") as stream:
        contents = stream.read(4097).decode("utf-8")
    lines = contents.split("\n")
    if len(lines) != 6 or lines[:4] != [
        "#!/usr/bin/env sh", "set -eu", f"export ORCA_USER_DATA_PATH='{orca}'",
        "unset BUN_OPTIONS NODE_OPTIONS NODE_REPL_EXTERNAL_MODULE ELECTRON_RUN_AS_NODE",
    ] or lines[5]:
        return False
    command = EXEC_LINE.fullmatch(lines[4])
    if command is None:
        return False
    node, entrypoint = (Path(item) for item in command.groups())
    for path, pattern in ((node, NODE_PATH), (entrypoint, ENTRYPOINT_PATH)):
        if not path.is_relative_to(remote) or not pattern.fullmatch(path.relative_to(remote).as_posix()):
            return False
        if not _owned_path(path, remote):
            return False
    return os.access(node, os.X_OK)


def resolve_orca_cli(configured: str, search_path: str) -> tuple[str, Path] | None:
    if not configured or configured == "orca":
        return None
    if not Path(configured).is_absolute() and Path(configured).name != configured:
        return None
    try:
        selected = shutil.which(configured, path=search_path)
        if not selected or not Path(selected).is_absolute() or RESTRICTED_META.search(shlex.quote(selected)):
            return None
        home = Path.home().resolve(strict=True)
        managed = home / MANAGED_LAUNCHER
        if Path(selected) == managed:
            if configured == str(managed) and _managed_launcher(managed, home, search_path):
                return selected, managed
            return None
        target = Path(selected).resolve(strict=True)
        # Reject the GNOME 'orca' executable, including renamed symlinks to it.
        if target.is_file() and (
            target.name in {"orca-ide", "orca-dev"}
            or target.parts[-5:] == ("Orca.app", "Contents", "Resources", "bin", "orca")
        ):
            return selected, target
    except (OSError, RuntimeError, ValueError):
        pass
    return None
