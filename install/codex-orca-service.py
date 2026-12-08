"""Install and activate the managed user-service drop-in."""

import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from tempfile import NamedTemporaryFile

from render_config import _codex_notice  # pyright: ignore[reportImplicitRelativeImport]

UNIT = "orca-serve.service"
SYSTEM_PATH = "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"
LEGACY = re.compile(r'\[Service\]\nEnvironment="PATH=((?:\\[\\"]|[^"\\\r\n])+)"\n')


def escape(value: str) -> str:
    return value.replace("\\", "\\\\").replace('"', '\\"').replace("%", "%%")


def configure(home: Path, prefix: Path) -> int:
    if any(char in str(path) for path in (home, prefix) for char in ":\r\n"):
        raise ValueError("use caminhos de instalação sem dois-pontos ou quebra de linha")
    directory = home / ".config/systemd/user" / f"{UNIT}.d"
    target = directory / "10-agent-code-toolkit.conf"
    legacy = directory / "99-agent-code-toolkit-path.conf"
    service_path = f"{prefix}/bin:{home}/.local/bin:{home}/.npm-global/bin:{SYSTEM_PATH}"
    managed = (
        f'[Service]\nEnvironment="PATH={escape(service_path)}"\n'
        f'Environment="AGENT_CODE_TOOLKIT_PREFIX={escape(str(prefix))}"\n'
    )
    if target.is_symlink():
        raise ValueError(f"preserve e revise o link simbólico {str(target)!r}")
    previous = target.read_bytes().decode("utf-8") if target.exists() else ""
    if legacy.exists() or legacy.is_symlink():
        candidates = {escape(str(prefix))}
        for line in previous.splitlines():
            if line.startswith('Environment="AGENT_CODE_TOOLKIT_PREFIX=') and line.endswith('"'):
                candidates.add(line[len('Environment="AGENT_CODE_TOOLKIT_PREFIX='):-1])
        match = None if legacy.is_symlink() else LEGACY.fullmatch(legacy.read_bytes().decode("utf-8", errors="replace"))
        if not match or not any(match[1].startswith(f"{item}/bin:") for item in candidates):
            raise ValueError(f"conflito com drop-in não gerenciado {str(legacy)!r}; arquivo preservado")

    if previous != managed:
        directory.mkdir(parents=True, exist_ok=True)
        with NamedTemporaryFile("w", encoding="utf-8", dir=directory, delete=False) as stream:
            temporary = Path(stream.name)
            try:
                _ = stream.write(managed)
                stream.close()
                temporary.replace(target)
            finally:
                temporary.unlink(missing_ok=True)
    if legacy.is_file():
        legacy.unlink()

    systemctl = shutil.which("systemctl")
    if not systemctl or control(systemctl, "show-environment").returncode:
        _codex_notice("Orca: configuração gravada, ativação pendente. Próximo passo: restabeleça o gerenciador de usuário.")
        return 0

    env = {**os.environ, "PATH": service_path, "AGENT_CODE_TOOLKIT_PREFIX": str(prefix)}
    for args in (("import-environment", "PATH", "AGENT_CODE_TOOLKIT_PREFIX"), ("daemon-reload",)):
        if control(systemctl, *args, env=env).returncode:
            raise ValueError(f"falha do gerenciador de usuário ao executar {args[0]}")
    state = control(systemctl, "show", "--property=ActiveState", "--value", UNIT, env=env)
    if state.returncode or not state.stdout.strip():
        raise ValueError("não foi possível consultar o estado de orca-serve.service")
    if state.stdout.strip() == "active" and control(systemctl, "restart", UNIT, env=env).returncode:
        raise ValueError("não foi possível reiniciar orca-serve.service")
    return 0


def control(command: str, *args: str, env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    # Executable resolved from the installing user's PATH; all arguments are fixed.
    return subprocess.run(
        [str(Path(command).resolve()), "--user", *args], env=env, stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL, text=True, check=False, timeout=60,
    )


def main() -> int:
    try:
        return configure(Path.home(), Path(sys.argv[1]).resolve())
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        _codex_notice(f"Orca: {exc}. Próximo passo: confira a unidade e reaplique a instalação.")
        return 1


if __name__ == "__main__":
    sys.exit(main())
