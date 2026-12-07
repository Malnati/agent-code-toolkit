"""Add the toolkit prefix to an existing Orca unit's next service environment."""

import shlex
import sys
from pathlib import Path


def main() -> None:
    bin_dir = str(Path(sys.argv[1]) / "bin")
    unit_path = Path.home() / ".config/systemd/user/orca-serve.service.d/99-agent-code-toolkit-path.conf"
    environment = shlex.split(sys.stdin.read())
    service_path = next((value[5:] for value in environment if value.startswith("PATH=")), "")
    if not service_path:
        service_path = "/usr/local/bin:/usr/bin:/bin"
    if service_path.split(":")[0] == bin_dir:
        return
    value = f"{bin_dir}:{service_path}".replace("\\", "\\\\").replace('"', '\\"').replace("%", "%%")
    new_config = f'[Service]\nEnvironment="PATH={value}"\n'
    if unit_path.is_file() and unit_path.read_text() == new_config:
        return
    unit_path.parent.mkdir(parents=True, exist_ok=True)
    temporary = unit_path.with_suffix(".tmp")
    with temporary.open("x") as handle:
        _ = handle.write(new_config)
    _ = temporary.replace(unit_path)


if __name__ == "__main__":
    main()
