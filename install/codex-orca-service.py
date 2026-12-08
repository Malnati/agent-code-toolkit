"""Set the toolkit environment for the Orca user unit."""

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from tempfile import NamedTemporaryFile

from codex_orca_runtime import ENV_KEYS, UNIT, expected_environment, process_environment, unit_state
from render_config import _codex_notice

MANAGED_UNIT = "# Created by agent-code-toolkit\n"
UNIT_DIR = ".config/systemd/user"
# Recognize the exact layout previously emitted by the installer.
VALUE = r'((?:\\[\\"]|[^"\\\r\n])+)'
LEGACY = re.compile(rf'\[Service\]\nEnvironment="PATH={VALUE}"\n')
DROP_IN = re.compile(rf'\[Service\]\nEnvironment="PATH={VALUE}"\nEnvironment="AGENT_CODE_TOOLKIT_PREFIX={VALUE}"\n')


def escape(value: str) -> str:
    return value.replace("\\", "\\\\").replace('"', '\\"').replace("%", "%%")


def atomic_write(target: Path, content: str, *, replace: bool) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile("w", encoding="utf-8", dir=target.parent, delete=False) as stream:
        temporary = Path(stream.name)
        try:
            _ = stream.write(content)
            stream.close()
            if replace:
                temporary.replace(target)
            else:
                # Publish the complete file only if its destination is still absent.
                target.hardlink_to(temporary)
        finally:
            temporary.unlink(missing_ok=True)


def default_unit(home: Path) -> str:
    cli = shutil.which("orca-ide")
    if cli is None or not Path(cli).is_absolute():
        raise ValueError("orca-ide indisponível para criar a unidade de loopback")
    return (
        MANAGED_UNIT
        + "[Unit]\nDescription=Orca server (loopback)\nStartLimitIntervalSec=900\nStartLimitBurst=5\n\n"
        + f'[Service]\nType=exec\nExecStart="{escape(cli)}" serve --supervise --no-pairing '
        + "--bind 127.0.0.1 --refuse-public\n"
        + f'Environment="ORCA_USER_DATA_PATH={escape(str(home / ".config/orca"))}"\n'
        + "Restart=on-failure\nRestartSec=10\nTimeoutStopSec=90\nKillMode=process\nTasksMax=infinity\n\n"
        + "[Install]\nWantedBy=default.target\n"
    )


def write_drop_in(unit: Path, expected: dict[str, str]) -> None:
    directory = unit.with_suffix(".service.d")
    target = directory / "10-agent-code-toolkit.conf"
    legacy = directory / "99-agent-code-toolkit-path.conf"
    managed = "[Service]\n" + "".join(f'Environment="{key}={escape(value)}"\n' for key, value in expected.items())
    if target.is_symlink():
        raise ValueError(f"conflito com drop-in externo {str(target)!r}")
    previous = target.read_text(encoding="utf-8") if target.exists() else None
    match = DROP_IN.fullmatch(previous) if previous is not None else None
    if previous is not None and (not match or not match[1].startswith(f"{match[2]}/bin:")):
        raise ValueError(f"conflito com drop-in externo {str(target)!r}")
    if legacy.exists() or legacy.is_symlink():
        candidates = {escape(expected["AGENT_CODE_TOOLKIT_PREFIX"])}
        if match:
            candidates.add(match[2])
        old = None if legacy.is_symlink() else LEGACY.fullmatch(legacy.read_text(encoding="utf-8"))
        if not old or not any(old[1].startswith(f"{item}/bin:") for item in candidates):
            raise ValueError(f"conflito com drop-in externo {str(legacy)!r}")
    if previous != managed:
        atomic_write(target, managed, replace=previous is not None)
    if legacy.is_file():
        legacy.unlink()


def control(systemctl: str, *args: str, env: dict[str, str] | None = None) -> bool:
    # The installing user's systemctl receives fixed arguments.
    return subprocess.run(
        [systemctl, "--user", *args], env=env, stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL, check=False, timeout=60,
    ).returncode == 0


def service_property(name: str) -> list:
    output = subprocess.check_output(
        ["/usr/bin/busctl", "--user", "--json=short", "get-property", "org.freedesktop.systemd1",
         "/org/freedesktop/systemd1/unit/orca_2dserve_2eservice", "org.freedesktop.systemd1.Service", name],
        text=True, stderr=subprocess.DEVNULL, timeout=10,
    )
    return json.loads(output)["data"]


def check_effective_environment(expected: dict[str, str]) -> None:
    # Ask systemd to interpret the final unit settings and any EnvironmentFiles.
    # The probe only prints the two managed variables, never the rest of the file.
    assignments = (item.partition("=") for item in service_property("Environment"))
    actual = {key: value for key, _, value in assignments if key in expected}
    if actual != expected:
        raise ValueError("conflito em Environment da unidade ou dos drop-ins Orca")
    removed = set(service_property("UnsetEnvironment"))
    if removed.intersection((*ENV_KEYS, *(f"{key}={value}" for key, value in expected.items()))):
        raise ValueError("conflito em UnsetEnvironment da unidade ou dos drop-ins Orca")
    files = service_property("EnvironmentFiles")
    if files:
        properties = [
            f"--property=EnvironmentFile={'-' if optional else ''}{path.replace('%', '%%')}"
            for path, optional in files
        ]
        result = subprocess.run(
            ["/usr/bin/systemd-run", "--user", "--wait", "--pipe", "--quiet", *properties,
             *(f"--setenv={key}={value}" for key, value in expected.items()),
             "/usr/bin/printenv", "--null", *ENV_KEYS],
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, check=False, timeout=20,
        )
        if result.returncode or result.stdout != b"".join(os.fsencode(expected[key]) + b"\0" for key in ENV_KEYS):
            raise ValueError("conflito ou leitura indisponível em EnvironmentFile da unidade Orca")


def configure(home: Path, prefix: Path, *, provision: bool) -> int:
    if any(char in str(path) for path in (home, prefix) for char in ":\r\n"):
        raise ValueError("use caminhos de instalação sem dois-pontos ou quebra de linha")
    unit = home / UNIT_DIR / UNIT
    expected = expected_environment(home, prefix)
    systemctl = shutil.which("systemctl")
    if not systemctl or not control(systemctl, "show-environment"):
        if provision:
            raise ValueError("gerenciador de usuário indisponível")
        write_drop_in(unit, expected)
        _codex_notice("Orca: configuração gravada, ativação pendente. Próximo passo: restabeleça o gerenciador de usuário.")
        return 0

    # Reload first to pick up operator changes, including newly added drop-ins.
    if not control(systemctl, "daemon-reload"):
        raise ValueError("falha ao executar daemon-reload")
    state = unit_state(systemctl)
    if state.get("LoadState") == "not-found" and provision:
        atomic_write(unit, default_unit(home), replace=False)
    elif state.get("LoadState") != "loaded":
        raise ValueError("unidade Orca indisponível ou inválida; configuração externa preservada")

    write_drop_in(unit, expected)
    if not control(systemctl, "daemon-reload"):
        raise ValueError("falha ao executar daemon-reload")
    state = unit_state(systemctl)
    if state.get("LoadState") != "loaded":
        raise ValueError("unidade Orca inválida após daemon-reload; configuração externa preservada")
    check_effective_environment(expected)
    if not control(systemctl, "import-environment", *ENV_KEYS, env={**os.environ, **expected}):
        raise ValueError("falha ao importar o ambiente no gerenciador de usuário")

    active = state.get("ActiveState") == "active"
    if provision and state.get("FragmentPath") == str(unit) and not unit.is_symlink():
        with unit.open(encoding="utf-8") as stream:
            managed = stream.readline() == MANAGED_UNIT
        if managed and not control(systemctl, "is-enabled", UNIT):
            if not control(systemctl, "enable", UNIT):
                raise ValueError("não foi possível habilitar orca-serve.service")
        if managed and not active:
            if not control(systemctl, "start", UNIT):
                raise ValueError("não foi possível iniciar orca-serve.service")
            active = True
            state = unit_state(systemctl)
    if active and process_environment(int(state["MainPID"])) != expected:
        if not control(systemctl, "restart", UNIT):
            raise ValueError("não foi possível reiniciar orca-serve.service")
        state = unit_state(systemctl)
        if state.get("ActiveState") != "active" or process_environment(int(state["MainPID"])) != expected:
            raise ValueError("o processo Orca ativo diverge do ambiente esperado; configuração externa preservada")
    return 0


def main() -> int:
    try:
        return configure(Path.home(), Path(sys.argv[1]).resolve(), provision=sys.argv[2:] == ["--provision"])
    except (KeyError, OSError, ValueError, subprocess.SubprocessError) as exc:
        _codex_notice(f"Orca: {exc}. Próximo passo: confira a unidade e reaplique a instalação.")
        return 1


if __name__ == "__main__":
    sys.exit(main())
