"""Verify complete content coverage of the out-of-band approved bundle."""
import hashlib
import re
from pathlib import Path

TOOLS = {"hadolint", "conftest", "betterleaks", "trivy", "dockle", "syft", "grype", "opengrep"}


def verify(root):
    manifest = {}
    for line in (root / "SHA256SUMS").read_text().splitlines():
        entry = re.fullmatch(r"([0-9a-f]{64})  (requirements\.lock|(?:tools|wheels)/[A-Za-z0-9_.+-]+)", line)
        if entry is None or entry[2] in manifest:
            raise ValueError("invalid checksum manifest")
        manifest[entry[2]] = entry[1]
    expected = {"requirements.lock", *(f"tools/{name}" for name in TOOLS)}
    if not expected <= manifest.keys():
        raise ValueError("incomplete bundle")
    if {p.name for p in (root / "tools").iterdir()} != TOOLS:
        raise ValueError("unexpected tool")
    actual = {"requirements.lock"}
    for folder in ("tools", "wheels"):
        if (root / folder).is_symlink():
            raise ValueError("linked directory")
        for p in (root / folder).iterdir():
            actual.add(f"{folder}/{p.name}")
    if actual != manifest.keys():
        raise ValueError("checksum coverage mismatch")
    for name, digest in manifest.items():
        path = root / name
        if path.is_symlink() or not path.is_file():
            raise ValueError("invalid bundle member")
        if name.startswith("tools/") and not path.stat().st_mode & 0o111:
            raise ValueError("non-executable tool")
        with path.open("rb") as handle:
            if hashlib.file_digest(handle, "sha256").hexdigest() != digest:
                raise ValueError("bundle digest mismatch")


if __name__ == "__main__":
    verify(Path("/vendor"))
