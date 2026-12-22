#!/usr/bin/env python3
"""Renderiza configuracao idempotente do toolkit para o Codex.

Modos:

- ``mantis`` (padrao): registra/remove o guardrail MANTIS e o bloco de regras.
- ``mcp``: registra/remove os servidores MCP ast-grep e serena. MCPs adicionais sao configurados pelo usuario.

Toda escrita e atomica, com backup datado, e apenas entradas gerenciadas pelo
comando exato do MANTIS sao removidas antes de recriar. JSON/TOML invalido falha
fechado em vez de ser sobrescrito. ``--dry-run`` imprime o plano sem escrever.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shlex
import shutil
import stat
import sys
import tomllib
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

if __package__:
    from .mcp_install import external_command
else:
    from mcp_install import external_command  # pyright: ignore[reportImplicitRelativeImport]

BEGIN_MARKER = "<!-- BEGIN agent-code-toolkit -->"
END_MARKER = "<!-- END agent-code-toolkit -->"
TOML_BEGIN = "# BEGIN agent-code-toolkit"
TOML_END = "# END agent-code-toolkit"

RULES_BODY = """<!-- BEGIN agent-code-toolkit -->
## Toolkit de codigo do Codex

- Analise de duplicidade: rode `analyze-similarity --target <repo> --output-dir <repo>/.report/similarity`
  antes de criar funcoes, classes, hooks ou servicos novos.
- Nomes e estrutura: siga o `.ls-lint.yml` do repositorio; o guardrail MANTIS
  bloqueia nomes fora do padrao antes da gravacao quando `.ls-lint.yml` existe.
- Python: `ruff check` e `basedpyright`; TypeScript: `prettier --check` e `eslint`
  quando o projeto declara a configuracao correspondente.
- Busca estrutural: use o MCP `ast-grep`; para navegação semântica, prefira
  `serena`. Se o MCP estrutural estiver indisponível, interrompa a busca e
  confira o registro. Busca literal de documentos e logs continua permitida.
- Memoria entre sessoes e MCPs adicionais sao escolhas explicitas do usuario.
<!-- END agent-code-toolkit -->"""


def _log(message: str) -> None:
    print(message)


def _warn(message: str) -> None:
    print(f"AVISO: {message}", file=sys.stderr)


def _die(message: str, next_step: str) -> int:
    print(f"ERRO: {message}", file=sys.stderr)
    print(f"Próximo passo: {next_step}", file=sys.stderr)
    return 2


def _backup(path: Path) -> None:
    if not path.is_file():
        return
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")
    backup = path.with_name(f"{path.name}.bak.{stamp}")
    shutil.copy2(path, backup)
    _log(f"backup: {backup}")


def _write_text(path: Path, text: str, dry_run: bool) -> None:
    if dry_run:
        _log(f"[dry-run] escrever {path}")
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.is_file() and path.read_text(encoding="utf-8") == text:
        return
    _backup(path)
    tmp = path.with_name(f".{path.name}.tmp")
    mode = stat.S_IMODE(path.stat().st_mode) if path.is_file() else 0o600
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, mode)
    os.fchmod(fd, mode)
    os.close(fd)
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(path)


def _load_json(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except ValueError as exc:
        raise ValueError(f"JSON invalido em {path}: {exc}") from exc
    if not isinstance(data, dict):
        raise TypeError(f"JSON invalido em {path}: a raiz precisa ser objeto")
    return data


def _write_json(path: Path, data: dict[str, Any], dry_run: bool) -> None:
    _write_text(path, json.dumps(data, indent=2, ensure_ascii=False) + "\n", dry_run)


def _guard_command(prefix: Path, phase: str, fmt: str) -> str:
    guard = prefix / "bin" / "mantis-guard"
    suffix = "" if fmt == "stderr" else f" --format {fmt}"
    return f"{shlex.quote(str(guard))} --phase {phase}{suffix}"


def _upsert_text_block(path: Path, body: str, dry_run: bool) -> None:
    current = path.read_text(encoding="utf-8") if path.is_file() else ""
    if BEGIN_MARKER in current and END_MARKER in current:
        start = current.index(BEGIN_MARKER)
        end = current.index(END_MARKER, start) + len(END_MARKER)
        updated = current[:start] + body + current[end:]
    else:
        separator = "" if not current or current.endswith("\n") else "\n"
        updated = current + separator + ("\n" if current else "") + body + "\n"
    _write_text(path, updated, dry_run)


def _remove_text_block(path: Path, dry_run: bool) -> None:
    if not path.is_file():
        return
    current = path.read_text(encoding="utf-8")
    if BEGIN_MARKER not in current or END_MARKER not in current:
        return
    start = current.index(BEGIN_MARKER)
    end = current.index(END_MARKER, start) + len(END_MARKER)
    while end < len(current) and current[end] == "\n":
        end += 1
    _write_text(path, current[:start] + current[end:], dry_run)


# --------------------------------------------------------------------------
# MANTIS para Codex
# --------------------------------------------------------------------------


def _codex_notice(message: str) -> None:
    report = os.environ.get("TOOLKIT_INSTALL_REPORT")
    if report:
        with Path(report).open("a", encoding="utf-8") as stream:
            print(message, file=stream)
    else:
        print(message, file=sys.stderr)


class CodexPolicyError(ValueError):
    """A safe-to-display Codex configuration diagnostic."""


def _codex_home(home: Path) -> Path:
    override = os.environ.get("CODEX_HOME")
    return Path(override).expanduser().resolve() if override else home / ".codex"


def _codex_guard_tokens(hook: Any, prefix: Path, phase: str, *, migrate: bool = True) -> list[str]:
    if (
        not isinstance(hook, dict) or hook.get("type", "command") != "command"
        or not isinstance(hook.get("command"), str)
    ):
        return []
    try:
        tokens = shlex.split(hook["command"])
    except ValueError:
        return []
    if shlex.join(tokens) != hook["command"]:
        return []
    command = tokens[2:] if tokens[:2] == ["python3", "-B"] else tokens
    if not command or not Path(command[0]).is_absolute():
        return []
    launcher = Path(command[0])
    args = command[1:]
    at_prefix = launcher.resolve() == (prefix / "bin/mantis-guard").resolve()
    generated = (
        migrate and launcher.parts[-2:] == ("bin", "mantis-guard")
        and hook.get("statusMessage") == "Valida padroes MANTIS do repositorio"
    )
    if not (at_prefix or generated):
        return []
    normal = ["--phase", phase, "--format", "codex"]
    if args == normal or (at_prefix and args == normal[:2]):
        return command
    if args != [*normal, "--restricted-shell", str(launcher.with_name("toolkit-doctor"))]:
        return []
    if at_prefix:
        return [str(prefix / "bin/mantis-guard"), *normal, "--restricted-shell", str(prefix / "bin/toolkit-doctor")]
    return command


def _codex_restricted(prefix: Path, hooks: dict[str, Any]) -> bool:
    if (
        os.environ.get("CODEX_RESTRICTED_PROFILE") == "1"
        or os.environ.get("CODEX_MCP_APPROVAL")
    ):
        return True
    return any(
        "--restricted-shell" in _codex_guard_tokens(hook, prefix, phase)
        for event, phase in (("PreToolUse", "pre"), ("PostToolUse", "post"))
        if isinstance(hooks.get(event, []), list)
        for group in hooks.get(event, [])
        if isinstance(group, dict) and isinstance(group.get("hooks"), list)
        for hook in group["hooks"]
    )


def _codex_config_update(path: Path) -> str | None:
    try:
        current = path.read_bytes().decode("utf-8") if path.exists() else ""
        parsed = tomllib.loads(current)
    except (UnicodeError, tomllib.TOMLDecodeError):
        raise CodexPolicyError(f"TOML inválido em {str(path)!r}") from None

    features = parsed.get("features", {})
    if not isinstance(features, dict):
        raise CodexPolicyError(f"chave incompatível em {str(path)!r}: features")
    wanted = {"hooks": True, "code_mode": False, "code_mode_only": False, "shell_snapshot": False}
    for key, expected in wanted.items():
        if key in features and features[key] is not expected:
            raise CodexPolicyError(f"chave incompatível em {str(path)!r}: features.{key}")
    if "allow_login_shell" in parsed and parsed["allow_login_shell"] is not False:
        raise CodexPolicyError(f"chave incompatível em {str(path)!r}: allow_login_shell")

    newline = "\r\n" if "\r\n" in current else "\n"
    root = "" if "allow_login_shell" in parsed else "allow_login_shell = false" + newline
    missing = {key: value for key, value in wanted.items() if key not in features}
    if not missing:
        return root + current if root else None
    entries = [f"{key} = {str(value).lower()}" for key, value in missing.items()]
    block = newline.join(entries) + newline
    candidates: list[tuple[int, str]] = []
    if "features" not in parsed:
        separator = "" if not current or current.endswith("\n") else newline
        candidates.append((len(current), separator + "[features]" + newline + block))
    else:
        offset = 0
        for line in current.splitlines(keepends=True):
            offset += len(line)
            if not line.lstrip().startswith("["):
                continue
            try:
                is_header = tomllib.loads(line) == {"features": {}}
            except tomllib.TOMLDecodeError:
                continue
            if is_header:
                separator = "" if line.endswith("\n") else newline
                candidates.append((offset, separator + block))
        candidates.append((0, "".join(f"features.{entry}{newline}" for entry in entries)))
        # An existing inline table is sealed: insert inside its closing brace.
        # Reparse and compare the entire document so braces in strings or in
        # unrelated inline tables cannot be mistaken for the features table.
        inline = (", " if features else "") + ", ".join(entries)
        if any(line.lstrip().startswith(("features", '"features"', "'features'")) for line in current.splitlines()):
            candidates.extend((match.start(), inline) for match in re.finditer(r"[ \t]*}", current))

    expected = {**parsed, "allow_login_shell": False, "features": {**features, **missing}}
    reference = json.dumps(expected, sort_keys=True, default=str)
    for offset, insertion in candidates:
        updated = root + current[:offset] + insertion + current[offset:]
        try:
            if json.dumps(tomllib.loads(updated), sort_keys=True, default=str) == reference:
                return updated
        except tomllib.TOMLDecodeError:
            continue
    raise CodexPolicyError(f"não foi possível inserir features sem mover chaves em {str(path)!r}")


def _restricted_native_rules(home: Path, codex: Path, restricted: bool, uninstall: bool) -> tuple[Path, str] | None:
    dedicated = home.resolve() / ".codex-mantis"
    if sys.platform != "linux" or codex != dedicated:
        return None
    if dedicated.is_symlink() or (home / ".codex").resolve() == dedicated:
        raise CodexPolicyError("CODEX_HOME do perfil restrito precisa ser exclusivo")
    path = dedicated / "rules/mantis-restricted.rules"
    source = Path(__file__).resolve().parent / "assets/codex/mantis-restricted.rules"
    if not (restricted or uninstall):
        return None
    if path.parent.is_symlink() or path.is_symlink():
        raise CodexPolicyError("destino das regras nativas não pode ser um link simbólico")
    content = source.read_text(encoding="utf-8")
    if path.exists() and (not path.is_file() or path.read_text(encoding="utf-8") != content):
        if uninstall:
            return None
        raise CodexPolicyError("arquivo de regras nativas conflitante em CODEX_HOME")
    return path, content


def _mantis_codex(home: Path, prefix: Path, uninstall: bool, dry_run: bool) -> list[Path]:
    codex = _codex_home(home)
    path = codex / "hooks.json"
    if uninstall and not path.is_file():
        native = _restricted_native_rules(home, codex, False, True)
        if native and not dry_run:
            native[0].unlink(missing_ok=True)
        return [path]
    data = _load_json(path)
    before = json.dumps(data)
    hooks = data.setdefault("hooks", {})
    if not isinstance(hooks, dict):
        raise ValueError(f"JSON inválido em {str(path)!r}: hooks precisa ser objeto")
    restricted = not uninstall and _codex_restricted(prefix, hooks)
    native = _restricted_native_rules(home, codex, restricted, uninstall)
    plans = {}
    if restricted:
        destinations = [codex / "config.toml", *sorted(codex.glob("*.config.toml"))]
        for destination in destinations:
            if destination != destinations[0] and not destination.is_file():
                continue
            if destination.is_symlink():
                raise CodexPolicyError(f"destino TOML é um link simbólico: {str(destination)!r}")
            updated = _codex_config_update(destination)
            if updated is not None:
                plans[destination] = updated

    events = [("PreToolUse", "pre"), ("PostToolUse", "post")]
    if restricted or uninstall and "Stop" in hooks:
        events.append(("Stop", "stop"))
    for event, phase in events:
        if not isinstance(hooks.get(event, []), list):
            raise ValueError(f"JSON inválido em {str(path)!r}: {event} precisa ser lista")
        command = _guard_command(prefix, phase, "codex")
        if restricted:
            command += " --restricted-shell " + shlex.quote(str(prefix / "bin/toolkit-doctor"))
        desired = shlex.split(command)
        managed = {
            "type": "command", "command": command,
            "statusMessage": "Valida padroes MANTIS do repositorio", "timeout": 15,
        }
        # Prefer an already correct command to avoid invalidating its trust
        # when an outdated duplicate appears earlier in the list.
        groups = hooks.get(event, [])
        recognized = {
            (i, j): tokens
            for i, group in enumerate(groups)
            if isinstance(group, dict) and isinstance(group.get("hooks"), list)
            for j, hook in enumerate(group["hooks"])
            if (tokens := _codex_guard_tokens(hook, prefix, phase, migrate=not uninstall))
        }
        if uninstall and not recognized:
            continue
        exact = next(
            ((i, j) for (i, j), tokens in recognized.items() if tokens == desired and not groups[i].get("matcher")),
            None,
        )
        first = next(iter(recognized), None)
        kept = []
        for i, group in enumerate(groups):
            if not isinstance(group, dict) or not isinstance(group.get("hooks"), list):
                kept.append(group)
                continue
            items = []
            for j, hook in enumerate(group["hooks"]):
                if (i, j) not in recognized:
                    items.append(hook)
                elif not uninstall and (i, j) == exact:
                    items.append(hook)
                elif not uninstall and exact is None and (i, j) == first:
                    if not group.get("matcher"):
                        items.append(managed)
                    else:
                        if items:
                            kept.append({**group, "hooks": items})
                            items = []
                        kept.append({"matcher": "", "hooks": [managed]})
            if items or not group["hooks"]:
                kept.append({**group, "hooks": items})
        if not uninstall and first is None:
            kept.append({"matcher": "", "hooks": [managed]})
        hooks[event] = kept
    for destination, updated in plans.items():
        _write_text(destination, updated, dry_run)
    if json.dumps(data) != before:
        _write_json(path, data, dry_run)
    if native:
        destination, content = native
        if uninstall:
            if not dry_run:
                destination.unlink(missing_ok=True)
        else:
            _write_text(destination, content, dry_run)
        return [path, destination]
    return [path]


MANTIS_HANDLERS = {"codex": _mantis_codex}
RULES_FILES = {"codex": (".codex", "AGENTS.md")}


def _development_policy(path: Path) -> str:
    deployment = os.environ.get("CODEX_VPS_DEPLOYMENT")
    if not deployment and path.is_file():
        # A portable upgrade must preserve an existing managed development profile.
        current = path.read_text(encoding="utf-8")
        managed = current.partition(BEGIN_MARKER)[2].partition(END_MARKER)[0]
        if "<!-- codex-vps-development -->" in managed:
            deployment = "codex-vps-development"
    if deployment != "codex-vps-development":
        return ""
    asset = Path(__file__).parent / "assets/codex/development.md"
    return "\n<!-- codex-vps-development -->\n" + asset.read_text(encoding="utf-8").strip() + "\n"


def _render_rules(engine: str, home: Path, prefix: Path, uninstall: bool, dry_run: bool) -> list[Path]:
    _, filename = RULES_FILES[engine]
    path = _codex_home(home) / filename
    if uninstall:
        _remove_text_block(path, dry_run)
    else:
        body = RULES_BODY
        if _codex_restricted(prefix, _load_json(path.with_name("hooks.json")).get("hooks", {})):
            doctor = shlex.quote(str(prefix / "bin/toolkit-doctor"))
            body = body.replace(END_MARKER, (
                "- O shell desta sessão permite consultas Git de leitura e "
                "`rg -F -- 'texto' README.md` em arquivos explícitos de documentação ou logs.\n"
                "- Na sessão restrita na VPS, execute o diagnóstico instalado sem argumentos.\n\n"
                "```sh\n" + doctor + "\n```\n\n"
                "- Para validar um diretório, mantenha o repositório solicitado e siga o resultado de "
                "`toolkit-doctor --workspace`.\n\n"
                "```sh\n" + doctor + " --workspace organização/repo --path diretório-relativo\n```\n\n"
                "- Use o slug canônico informado. Se o resultado passar, responda «validado, sem alterações necessárias». "
                "Se houver infrações, informe os caminhos e oriente a retomada em uma sessão aberta no checkout autorizado, "
                "onde os hooks existentes validam as edições. Se o diretório estiver indisponível, informe o "
                "slug canônico e o caminho solicitado, e oriente: confira o caminho relativo dentro do checkout "
                "localizado, sem pedir outra sessão. Se a identidade for ambígua, peça o slug correto.\n"
                "- SSH é opcional para administração da VPS. Respeite os limites desta sessão. "
                "Execute testes e operações Git nas rotas autorizadas pelo projeto.\n"
                + _development_policy(path) + END_MARKER
            ))
        _upsert_text_block(path, body, dry_run)
    return [path]


# --------------------------------------------------------------------------
# MCP para Codex
# --------------------------------------------------------------------------


def _mcp_entries(prefix: Path) -> dict[str, dict[str, Any]]:
    entries = {}
    for name in ("ast-grep", "serena"):
        command, args = external_command(name, prefix, "agent", installed=True)
        entries[name] = {"command": command, "args": args}
    return entries


def _toml_string(value: str) -> str:
    return json.dumps(value, ensure_ascii=False)


def _mcp_codex(
    path: Path, entries: dict[str, dict[str, Any]], uninstall: bool, dry_run: bool
) -> list[Path]:
    if uninstall and not path.is_file():
        return [path]
    current = path.read_text(encoding="utf-8") if path.is_file() else ""
    tomllib.loads(current)
    lines = current.splitlines()
    filtered: list[str] = []
    inside = False
    managed_section = False
    for line in lines:
        if line.strip() == TOML_BEGIN:
            inside = True
            managed_section = False
            continue
        if line.strip() == TOML_END:
            inside = False
            continue
        # Other installers may insert a table before our END comment. Preserve
        # those tables instead of treating marker placement as ownership.
        if inside and line.lstrip().startswith("["):
            header = line.strip().strip("[]").replace('"', "").replace("'", "")
            managed_section = any(
                header == f"mcp_servers.{name}" or header.startswith(f"mcp_servers.{name}.")
                for name in ("ast-grep", "serena")
            )
        if not inside or not managed_section:
            filtered.append(line)
    outside = "\n".join(filtered)
    if not uninstall:
        for name in entries:
            if f"[mcp_servers.{name}]" in outside or f'[mcp_servers."{name}"]' in outside:
                _warn(f"{path}: secao [mcp_servers.{name}] ja existe; mantendo a versao do usuario")
        blocks: list[str] = []
        for name, entry in entries.items():
            if f"[mcp_servers.{name}]" in outside or f'[mcp_servers."{name}"]' in outside:
                continue
            args = ", ".join(_toml_string(arg) for arg in entry["args"])
            block = f"[mcp_servers.{name}]\ncommand = {_toml_string(entry['command'])}\nargs = [{args}]\n"
            if "env" in entry:
                pairs = ", ".join(
                    f"{key} = {_toml_string(value)}" for key, value in entry["env"].items()
                )
                block += f"env = {{ {pairs} }}\n"
            blocks.append(block)
        if blocks:
            while filtered and not filtered[-1].strip():
                filtered.pop()
            if filtered:
                filtered.append("")
            filtered.extend([TOML_BEGIN, *blocks, TOML_END])
    text = "\n".join(filtered).rstrip("\n") + "\n"
    tomllib.loads(text)
    _write_text(path, text, dry_run)
    return [path]


def _render_mcp(home: Path, prefix: Path, uninstall: bool, dry_run: bool) -> list[Path]:
    entries = _mcp_entries(prefix)
    return _mcp_codex(_codex_home(home) / "config.toml", entries, uninstall, dry_run)


def _record_state(
    engine: str,
    mode: str,
    files: list[Path],
    state_dir: Path,
    uninstall: bool,
    dry_run: bool,
) -> None:
    state_path = state_dir / "managed.json"
    data = _load_json(state_path)
    record = data.setdefault(engine, {})
    if uninstall:
        record.pop(mode, None)
        if not record:
            data.pop(engine, None)
    else:
        record[mode] = [str(path) for path in files]
    if not data:
        if state_path.is_file() and not dry_run:
            state_path.unlink()
        return
    _write_json(state_path, data, dry_run)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Renderiza configuracao do agent-code-toolkit para o Codex.")
    parser.add_argument("--engine", default="codex", choices=sorted(MANTIS_HANDLERS))
    parser.add_argument("--mode", choices=("mantis", "mcp"), default="mantis")
    parser.add_argument("--prefix", required=True)
    parser.add_argument("--home", default=os.environ.get("HOME", ""))
    parser.add_argument("--uninstall", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)

    home = Path(args.home).expanduser().resolve()
    prefix = Path(args.prefix).expanduser().resolve()
    if not args.home:
        return _die("HOME nao definido", "defina HOME ou passe --home <diretorio>")

    try:
        if args.mode == "mantis":
            files = MANTIS_HANDLERS[args.engine](home, prefix, args.uninstall, args.dry_run)
            files += _render_rules(args.engine, home, prefix, args.uninstall, args.dry_run)
        else:
            files = _render_mcp(home, prefix, args.uninstall, args.dry_run)
        _record_state(
            args.engine,
            args.mode,
            files,
            prefix / "share" / "agent-code-toolkit" / "state",
            args.uninstall,
            args.dry_run,
        )
    except CodexPolicyError as exc:
        _codex_notice(f"ERRO: {exc}. Próximo passo: revise a configuração Codex manualmente.")
        return 2
    except (TypeError, ValueError) as exc:
        return _die(str(exc), "corrija o arquivo JSON/TOML manualmente e reexecute o instalador")
    except OSError as exc:
        return _die(
            f"falha de escrita: {exc}",
            "verifique permissoes e espaco em disco, depois reexecute o instalador",
        )

    action = "removido" if args.uninstall else "configurado"
    _log(f"[LOG] {args.engine}/{args.mode}: {action} ({len(files)} arquivo(s)). Próximo passo: confira o plano e o registro do Codex.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
