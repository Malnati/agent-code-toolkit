"""Inspect Orca's systemd unit and its current process."""

import os
import subprocess
from pathlib import Path

UNIT = "orca-serve.service"
SYSTEM_PATH = "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"
ENV_KEYS = ("PATH", "AGENT_CODE_TOOLKIT_PREFIX")


def expected_environment(home: Path, prefix: Path) -> dict[str, str]:
    return {
        "PATH": f"{prefix}/bin:{home}/.local/bin:{home}/.npm-global/bin:{SYSTEM_PATH}",
        "AGENT_CODE_TOOLKIT_PREFIX": str(prefix),
    }


def unit_state(systemctl: str) -> dict[str, str]:
    result = subprocess.check_output(
        [systemctl, "--user", "show", UNIT, "-p", "LoadState", "-p", "ActiveState", "-p", "MainPID",
         "-p", "FragmentPath", "-p", "DropInPaths", "-p", "InvocationID"],
        text=True, stderr=subprocess.DEVNULL, timeout=10,
    )
    return dict(line.split("=", 1) for line in result.splitlines() if "=" in line)


def process_environment(pid: int) -> dict[str, str]:
    # Select only the two settings managed by the toolkit. The process may hold secrets.
    entries = (Path("/proc") / str(pid) / "environ").read_bytes().split(b"\0")
    values = {}
    for entry in entries:
        key, _, value = entry.partition(b"=")
        if key in {b"PATH", b"AGENT_CODE_TOOLKIT_PREFIX"}:
            values[os.fsdecode(key)] = os.fsdecode(value)
    return values
