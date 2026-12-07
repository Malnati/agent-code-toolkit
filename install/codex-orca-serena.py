"""Configure the pinned Serena runtime to use the installed language server."""

import os
import sys
from io import StringIO
from pathlib import Path
from typing import Any

from mcp_install import Refusal, repo_git  # pyright: ignore[reportImplicitRelativeImport]
from render_config import _write_text  # pyright: ignore[reportImplicitRelativeImport]
from ruamel.yaml import YAML
from ruamel.yaml.error import YAMLError

yaml = YAML()


def load(path: Path) -> dict[str, Any]:
    if path.resolve() != path:
        raise ValueError(f"Caminho indireto: {path}")
    if not path.is_file():
        return {}
    data = yaml.load(path.read_text(encoding="utf-8"))
    if data is None:
        return {}
    if not isinstance(data, dict):
        raise TypeError(f"Esperado um mapa YAML em {path}")
    return data


def write(path: Path, data: dict[str, Any]) -> None:
    buffer = StringIO()
    yaml.dump(data, buffer)
    _write_text(path, buffer.getvalue(), False)


def main() -> None:
    prefix = Path(sys.argv[1])
    path = Path.home() / ".serena/serena_config.yml"
    server = prefix / "bin/basedpyright-langserver"
    if not server.is_file() or not os.access(server, os.X_OK):
        raise ValueError(f"Servidor local ausente: {server}")

    template = Path(sys.executable).parents[2] / "source/src/serena/resources/serena_config.template.yml"
    config = load(path)
    if not config:
        config = load(template)
    config.setdefault("projects", [])
    config.setdefault("trusted_project_path_patterns", [])
    for key in ("ls_specific_settings", "ls_priorities"):
        if config.get(key) is None:
            config[key] = {}
        if not isinstance(config[key], dict):
            raise TypeError(f"Esperado um mapa YAML em {key}")
    local = config["ls_specific_settings"].setdefault("python_basedpyright", {})
    local["ls_path"] = str(server)
    config["ls_priorities"].update(python=0, python_basedpyright=3)
    shell_tool = "execute_shell_command"
    if shell_tool in (config.get("fixed_tools") or []):
        config["fixed_tools"].remove(shell_tool)
        if not config["fixed_tools"]:
            raise ValueError("fixed_tools precisa declarar ferramentas além de execute_shell_command")
    if not config.get("fixed_tools"):
        optional = config.get("included_optional_tools") or []
        if shell_tool in optional:
            optional.remove(shell_tool)
        excluded = config.get("excluded_tools") or []
        if shell_tool not in excluded:
            config["excluded_tools"] = [*excluded, shell_tool]

    if len(sys.argv) == 2:
        write(path, config)
        return

    repo = Path(sys.argv[2])
    if config.get("project_serena_folder_location", "$projectDir/.serena") != "$projectDir/.serena":
        raise ValueError("A localização personalizada do projeto Serena requer validação offline explícita")
    project_path = repo / ".serena/project.yml"
    if project_path.resolve() != project_path:
        raise ValueError(f"Caminho indireto: {project_path}")
    project = load(project_path)
    local_path = project_path.with_name("project.local.yml")
    overrides = load(local_path)
    language_keys = ("language_servers", "languages", "language")
    selection = overrides if any(key in overrides for key in language_keys) else project
    keys = [key for key in language_keys if key in selection]
    if len(keys) > 1:
        raise ValueError(f"Seleções de servidor conflitantes em {project_path}")
    selected = selection.get(keys[0]) if keys else None
    if keys == ["language"] and isinstance(selected, str):
        selected = [selected]
    if selected is not None and (
        not isinstance(selected, list) or not all(isinstance(item, str) for item in selected)
    ):
        raise ValueError(f"Seleção de servidores inválida em {project_path}")

    settings = overrides.get("ls_specific_settings", project.get("ls_specific_settings")) or {}
    if "python_basedpyright" in settings:
        override = settings["python_basedpyright"]
        if override.get("ls_path", str(server)) != str(server):
            raise ValueError(f"ls_path do projeto não usa o BasedPyright instalado: {project_path}")
        # Serena merges the outer map, so supply the managed path in any project override.
        override["ls_path"] = str(server)
    pyright = (settings.get("python") or config["ls_specific_settings"].get("python") or {}).get("ls_path")
    if "python" in (selected or []) and pyright:
        explicit_path = Path(pyright).expanduser()
        if not explicit_path.is_absolute() or not explicit_path.is_file() or not os.access(explicit_path, os.X_OK):
            raise ValueError(f"Pyright explícito indisponível offline: {project_path}")

    migrated = [
        "python_basedpyright" if item == "python" and not pyright else item
        for item in (selected or [])
    ]
    for item in set(migrated) - {"python_basedpyright"}:
        print(f"AVISO: servidor explícito {item} preservado; confira sua prontidão offline.", file=sys.stderr)
    if keys:
        del selection[keys[0]]
    selection["language_servers"] = list(dict.fromkeys(migrated)) or ["python_basedpyright"]
    project.setdefault("project_name", repo.name)

    if repo_git(repo, "ls-files", "--", ".serena").stdout:
        raise ValueError(f".serena contém arquivos versionados em {repo}")
    if repo_git(repo, "check-ignore", "-q", "--", ".serena/project.yml", allowed=(0, 1)).returncode:
        exclude = repo_git(repo, "rev-parse", "--path-format=absolute", "--git-path", "info/exclude")
        exclude_path = Path(exclude.stdout.strip())
        content = exclude_path.read_text() if exclude_path.is_file() else ""
        if "/.serena/" not in content.splitlines():
            _write_text(exclude_path, content.rstrip("\n") + "\n/.serena/\n", False)
        if repo_git(repo, "check-ignore", "-q", "--", ".serena/project.yml", allowed=(0, 1)).returncode:
            raise ValueError(f"Git não exclui a configuração Serena em {repo}")
    write(path, config)
    write(project_path, project)
    if local_path.is_file():
        write(local_path, overrides)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, TypeError, AttributeError, Refusal, YAMLError) as exc:
        sys.exit(f"Configuração Serena offline: {exc}")
