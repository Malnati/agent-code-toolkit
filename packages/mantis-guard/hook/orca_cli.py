"""Resolve the Orca executable accepted by the restricted shell."""

import re
import shlex
import shutil
from pathlib import Path

RESTRICTED_META = re.compile(r"[\x00-\x1f\x60\x7f$\\<>|&;()*?\[\]{}~#!]")


def resolve_orca_cli(configured: str, search_path: str) -> tuple[str, Path] | None:
    if not configured or (not Path(configured).is_absolute() and Path(configured).name != configured):
        return None
    try:
        selected = shutil.which(configured, path=search_path)
        if not selected or not Path(selected).is_absolute() or RESTRICTED_META.search(shlex.quote(selected)):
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
