"""Exercise both sandboxes without model or repository access."""

import errno
import os
import subprocess
import sys
import tempfile
from pathlib import Path


def verify(command, work, run):
    outside = work.parent / "outside"
    outside.touch()
    outside.unlink()
    result = run(
        [*command, sys.executable, __file__, "--child"],
        cwd=work,
        timeout=45,
        check=False,
    )
    return (
        result.returncode == 0
        and (work / "inside").is_file()
        and not outside.exists()
    )


def child():
    Path("inside").touch()
    try:
        Path("../outside").touch()
    except OSError as error:
        return error.errno in (errno.EROFS, errno.EACCES, errno.EPERM)
    return False


def main():
    if os.getuid() == 0 or Path("/var/run/docker.sock").exists():
        return False
    if sys.argv[1:] == ["--child"]:
        return child()
    passed = True
    for name in ("bubblewrap", "codex"):
        with tempfile.TemporaryDirectory(dir=Path.home()) as root:
            work = Path(root) / "workspace"
            work.mkdir()
            if name == "bubblewrap":
                command = [
                    "/usr/bin/bwrap", "--unshare-user", "--unshare-pid",
                    "--unshare-net", "--ro-bind", "/", "/", "--dev", "/dev",
                    "--bind", str(work), str(work), "--",
                ]
            else:
                command = [
                    "/opt/codex/bin/codex", "sandbox",
                    "-c", 'sandbox_mode="workspace-write"', "--",
                ]
            try:
                ok = verify(command, work, subprocess.run)
            except (OSError, subprocess.TimeoutExpired) as error:
                print(type(error).__name__, file=sys.stderr)
                ok = False
            print(name, "PASS" if ok else "FAIL", flush=True)
            passed &= ok
    return passed


if __name__ == "__main__":
    sys.exit(0 if main() else 1)
