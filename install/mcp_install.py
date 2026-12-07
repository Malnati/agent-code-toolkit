"""Register MCPs locally; acquire only the dependencies approved by plan."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import stat
import subprocess
import sys
import tarfile
import tempfile
import tomllib
from datetime import datetime, timezone
from pathlib import Path
from zipfile import BadZipFile

if __package__:
    from . import mcp_dependencies as deps
else:
    import mcp_dependencies as deps

TOOLKIT = Path(__file__).resolve().parents[1]
ENGINES = ("antigravity", "claude", "codex", "copilot", "cursor", "opencode")
REPO_FILES = {"antigravity": ".agents/mcp_config.json", "claude": ".mcp.json",
              "codex": ".codex/config.toml", "copilot": ".mcp.json",
              "cursor": ".cursor/mcp.json"}
USER_FILES = {"antigravity": (".gemini/config", "mcp_config.json"),
              "claude": (".", ".claude.json"), "codex": (".codex", "config.toml"),
              "copilot": (".copilot", "mcp-config.json"), "cursor": (".cursor", "mcp.json")}
USER_ROOTS = {"codex": "CODEX_HOME", "copilot": "COPILOT_HOME"}
GATES = {"deploy-security-gate": ("deploy-sec-mcp", "run-isolated"),
         "py-deploy-sec-mcp": ("py-deploy-sec-mcp", "launch.py"),
         "ts-deploy-sec-mcp": ("ts-deploy-sec-mcp", "run-isolated")}
IMAGE = re.compile(r"[a-z0-9.-]+(?::[0-9]+)?/[a-z0-9_./-]+@sha256:[a-f0-9]{64}")
INPUTS = ("release", "policy", "databases", "artifacts")
TOKENS = re.compile(r'"(?:[^"\\]|\\.)*"|//[^\n\r]*|/\*.*?\*/|,\s*(?=[}\]])', re.S)


class Refusal(ValueError):
    """An expected rejection with a suitable operator action."""


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise Refusal("Argumentos inválidos. Próximo passo: consulte mcp --help.")


def summary(level, message, action, stream=None):
    print(f"[{level}] {message}. Próximo passo: {action}.", file=stream or sys.stderr)


def unique_pairs(pairs):
    value = {}
    for key, item in pairs:
        if key in value:
            raise ValueError("duplicate key")
        value[key] = item
    return value


def jsonc_mask(raw):
    def hide(match):
        value = match[0]
        return value if value.startswith('"') else re.sub(r"[^\r\n]", " ", value)
    # Remove comments first; a trailing comma may precede a comment.
    comments_removed = TOKENS.sub(lambda m: m[0] if m[0].startswith(",") else hide(m), raw)
    return TOKENS.sub(hide, comments_removed)


def read_object(raw, jsonc=False):
    data = json.loads(jsonc_mask(raw) if jsonc else raw, object_pairs_hook=unique_pairs)
    if not isinstance(data, dict):
        raise ValueError("expected object")
    return data


def encoded(value):
    return json.dumps(value, ensure_ascii=False, indent=2) + "\n"


def jsonc_edit(raw, path, entries):
    """Replace only the selected object members; preserve neighboring JSONC."""
    masked = jsonc_mask(raw)
    decoder = json.JSONDecoder()
    def space(pos):
        while pos < len(masked) and masked[pos].isspace():
            pos += 1
        return pos

    def members(pos):
        spans = {}
        pos = space(pos + 1)
        while masked[pos] != "}":
            key_start = pos
            key, end = decoder.raw_decode(masked, pos)
            value_start = space(space(end) + 1)
            _, value_end = decoder.raw_decode(masked, value_start)
            spans[key] = (key_start, value_start, value_end)
            pos = space(value_end)
            if masked[pos] == ",":
                pos = space(pos + 1)
        return spans, pos

    pos = space(0)
    for index, key in enumerate(path):
        spans, close = members(pos)
        if key not in spans:
            value = entries
            for name in reversed(path[index + 1:]):
                value = {name: value}
            last = next(reversed(spans), None)
            at = spans[last][2] if last else close
            insert = (", " if last else "") + json.dumps(key) + ": " + json.dumps(value, ensure_ascii=False)
            return raw[:at] + insert + raw[at:]
        pos = spans[key][1]
    spans, close = members(pos)
    old = {name: decoder.raw_decode(masked, span[1])[0] for name, span in spans.items()}
    if old == entries:
        return raw
    # Retain untouched members verbatim. Apply one edit at a time to keep spans valid.
    for name, span in spans.items():
        start, val, end = span
        if name in entries:
            if old[name] != entries[name]:
                changed = raw[:val] + json.dumps(entries[name], ensure_ascii=False) + raw[end:]
                return jsonc_edit(changed, path, entries)
            continue
        keys = list(spans)
        idx = keys.index(name)
        following = space(end)
        if following < close and masked[following] == ",":
            changed = raw[:start] + raw[end:following] + raw[following + 1:]
        elif idx:
            comma = space(spans[keys[idx - 1]][2])
            changed = raw[:comma] + raw[comma + 1:start] + raw[end:]
        else:
            # If this was the only member, remove a possible trailing comma as well.
            original = TOKENS.finditer(raw, end, close)
            comma = next((m.start() for m in original if m[0].startswith(",")), None)
            changed = raw[:start] + (raw[end:close] if comma is None
                                    else raw[end:comma] + raw[comma + 1:close]) + raw[close:]
        return jsonc_edit(changed, path, entries)
    name = next(name for name in entries if name not in old)
    last = next(reversed(spans), None)
    at = spans[last][2] if last else close
    insert = (", " if last else "") + json.dumps(name) + ": " + json.dumps(entries[name], ensure_ascii=False)
    return jsonc_edit(raw[:at] + insert + raw[at:], path, entries)


def repo_git(repo, *args, allowed=(0,)):
    clean = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
    proc = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True,
                          env=clean, check=False, timeout=10)
    if proc.returncode not in allowed:
        raise Refusal("Git não reconheceu o destino. Próximo passo: passe a raiz de um checkout com --repo.")
    return proc


def reject_links(path, root):
    if not path.is_relative_to(root):
        raise Refusal("Destino fora do escopo. Próximo passo: use uma configuração dentro do escopo selecionado.")
    for parent in (path, *path.parents):
        if not parent.is_relative_to(root):
            break
        if parent.is_symlink():
            raise Refusal(f"Link simbólico recusado: {path.name}. Próximo passo: use um destino normal e revisado.")


def open_code_target(root, version):
    plain, comments = root / "opencode.json", root / "opencode.jsonc"
    if (plain.exists() or plain.is_symlink()) and (comments.exists() or comments.is_symlink()):
        raise Refusal("Há dois arquivos OpenCode no mesmo escopo. Próximo passo: mantenha apenas o arquivo efetivo e repita.")
    if plain.exists() or plain.is_symlink():
        return plain
    if version == "1" and not comments.exists() and not comments.is_symlink():
        return plain
    return comments


def target_for(engine, scope, base, version):
    if engine == "opencode":
        root = base if scope == "repo" else Path(os.environ.get("XDG_CONFIG_HOME", base / ".config")) / "opencode"
        return open_code_target(root, version), root if scope == "user" else base
    if scope == "repo":
        return base / REPO_FILES[engine], base
    directory, filename = USER_FILES[engine]
    root = Path(os.environ.get(USER_ROOTS.get(engine, ""), base / directory)).expanduser().absolute()
    return root / filename, base if root.is_relative_to(base) else root


def read_target(path):
    if not path.exists():
        return None
    if not path.is_file():
        raise Refusal(f"Destino não é arquivo: {path.name}. Próximo passo: verifique o tipo do destino antes de repetir.")
    info = path.stat()
    if not info.st_mode & stat.S_IWUSR or getattr(info, "st_flags", 0) & (
        getattr(stat, "UF_IMMUTABLE", 0) | getattr(stat, "SF_IMMUTABLE", 0)
    ):
        raise Refusal(f"Arquivo protegido: {path.name}. Próximo passo: solicite revisão ao mantenedor.")
    return path.read_text(encoding="utf-8")


def catalog():
    data = read_object((TOOLKIT / "manifest/mcp.json").read_text())
    resources = data.get("resources")
    if data.get("schema_version") != 1 or not isinstance(resources, list) or not resources:
        raise ValueError("invalid inventory")
    names = set()
    for row in resources:
        if (row["resource"] != f'{row["server"]}/{row["tool"]}' or row["resource"] in names
            or row["server"] not in GATES or not isinstance(row["inputs"], list)
            or not row["outputs"] or not row["product"]):
            raise ValueError("invalid inventory entry")
        names.add(row["resource"])
    return data


def private_profile(path, repo=None):
    if path.is_symlink() or not path.is_absolute() or path.resolve() != path:
        raise Refusal("Perfil usa caminho não canônico. Próximo passo: forneça o caminho absoluto sem symlinks.")
    if repo and path.is_relative_to(repo):
        raise Refusal("Perfil está dentro do checkout. Próximo passo: mova o perfil para uma área privada e confiável.")
    info = path.stat()
    if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077 or info.st_size > 16_384:
        raise Refusal("Perfil não é privado ou é inválido. Próximo passo: use arquivo próprio com modo 0600 e até 16 KiB.")
    profile = read_object(path.read_text(encoding="utf-8"))
    if not isinstance(profile.get("image"), str) or not IMAGE.fullmatch(profile["image"]):
        raise Refusal("image não usa digest aprovado. Próximo passo: informe registry/repositório@sha256:<digest>.")
    if set(profile) != {"image", *INPUTS} or any(not isinstance(profile[k], str) for k in INPUTS):
        raise Refusal("Insumos incompletos no perfil. Próximo passo: preencha image, release, policy, databases e artifacts.")
    dirs = []
    for key in INPUTS:
        source = Path(profile[key])
        if (not source.is_absolute() or source == Path("/") or source.resolve() != source
            or not source.is_dir() or not re.fullmatch(r"/[A-Za-z0-9_./-]+", str(source))):
            raise Refusal(f"Insumo inválido: {key}. Próximo passo: forneça diretório absoluto, existente e sem links.")
        if any(source.is_relative_to(old) or old.is_relative_to(source) for old in dirs):
            raise Refusal("Insumos sobrepostos. Próximo passo: forneça quatro árvores independentes.")
        dirs.append(source)
    artifacts = dirs[-1].stat()
    if artifacts.st_uid != os.getuid() or artifacts.st_mode & 0o077:
        raise Refusal("Artefatos sem isolamento. Próximo passo: use diretório próprio com modo 0700.")
    if repo and any(p.is_relative_to(repo) or repo.is_relative_to(p) for p in dirs):
        raise Refusal("Insumos no checkout. Próximo passo: prepare snapshot e insumos em árvores separadas do checkout.")
    return profile


def gate_launch(server, file):
    profile = private_profile(file)
    prefix = TOOLKIT.parent.parent
    launch = prefix / "lib/agent-code-toolkit" / Path(*GATES[server])
    reject_links(launch, prefix)
    if not launch.is_file():
        raise Refusal("Lançador ausente. Próximo passo: reinstale o pacote a partir do toolkit aprovado.")
    env = {name: os.environ[name] for name in ("HOME", "PATH", "TMPDIR", "XDG_RUNTIME_DIR", "XDG_CONFIG_HOME", "LANG") if name in os.environ}
    deps.image_ready(profile["image"], allow_pull=False)
    out = tempfile.mkdtemp(prefix=f"{server}-", dir=profile["artifacts"])
    fields = [profile[k] for k in INPUTS[:-1]] + [out]
    if server == "py-deploy-sec-mcp":
        cmd = [sys.executable, "-B", str(launch), "mcp", profile["image"], *fields]
    else:
        keys = (("DEPLOY_SEC_IMAGE", "RELEASE_WORKSPACE", "INTERNAL_POLICIES", "OFFLINE_DATABASES", "AUDIT_ARTIFACTS")
                if server == "deploy-security-gate" else
                ("TS_SEC_IMAGE", "RELEASE_DIR", "TS_SEC_POLICY", "OFFLINE_VULN_DBS", "PIPELINE_ARTIFACTS"))
        env.update(zip(keys, [profile["image"], *fields], strict=True))
        cmd = [str(launch)]
    os.execve(cmd[0], cmd, env)


def external_command(name, prefix, context, *, installed=False):
    helper = prefix / "share/agent-code-toolkit/install/mcp_install.py"
    if not installed and not helper.is_file():
        helper = TOOLKIT / "install/mcp_install.py"
    return sys.executable, ["-B", str(helper), "_launch-tool", name, str(prefix), context]


def new_entry(data, name, engine, scope, prefix, config, repo, opencode_version, *, validate, dry_run=False):
    if name in GATES:
        if validate:
            if config is None:
                raise Refusal("Gate sem --gate-config. Próximo passo: prepare o perfil privado do servidor selecionado.")
            private_profile(config, repo)
        helper = prefix / "share/agent-code-toolkit/install/mcp_install.py"
        launch = prefix / "lib/agent-code-toolkit" / Path(*GATES[name])
        if validate:
            for path in (helper, launch):
                reject_links(path, prefix)
                if not path.is_file() or (repo and path.is_relative_to(repo)):
                    raise Refusal("Toolkit confiável não instalado no prefixo. Próximo passo: instale em um prefixo fora do checkout.")
        command, args = sys.executable, ["-B", str(helper), "_launch", name, str(config)]
    else:
        from_checkout = repo is not None and TOOLKIT.is_relative_to(repo)
        context = "copilot-cli" if engine == "copilot" and scope == "user" else "agent"
        command, args = external_command(name, prefix, context, installed=from_checkout)
        if validate:
            helper = Path(args[1])
            if (helper.is_symlink() or (not helper.is_file() and not (dry_run and from_checkout))
                or (repo and helper.is_relative_to(repo))):
                raise Refusal("Lançador não está numa origem confiável. Próximo passo: use o toolkit instalado fora do checkout.")
    if engine == "opencode":
        return {"type": "local", "command": [command, *args],
                **({"enabled": True} if opencode_version == "1" else {"disabled": False, "codemode": False})}
    entry = {"command": command, "args": args}
    if (scope == "repo" and engine in {"claude", "copilot"}) or engine == "copilot":
        tools = [r["tool"] for r in data["resources"] if r["server"] == name]
        entry.update(type="stdio", tools=tools or ["*"])
    return entry


def native_document(path, raw, engine, version):
    if engine == "codex":
        return tomllib.loads(raw or "").get("mcp_servers", {}), None, ()
    data = read_object(raw or "{}", path.suffix == ".jsonc")
    keys = (("mcp", "servers") if version == "2" else ("mcp",)) if engine == "opencode" else ("mcpServers",)
    cursor = data
    for key in keys:
        if not isinstance(cursor, dict):
            raise ValueError("wrong configuration object")
        cursor = cursor.get(key, {})
    if not isinstance(cursor, dict):
        raise ValueError("wrong server object")
    if engine == "opencode" and version == "1" and "servers" in cursor:
        raise ValueError("OpenCode v2 configuration selected as v1")
    if engine == "opencode" and version == "2":
        options = data.get("mcp", {})
        if any(isinstance(v, dict) and "type" in v for k, v in options.items() if k != "servers"):
            raise ValueError("OpenCode v1 configuration selected as v2")
    return cursor, data, keys


def native_render(path, raw, engine, old, current, data, keys):
    if engine == "codex":
        updated = raw or ""
        for name in sorted(old.keys() - current.keys() | {key for key in current if old.get(key) != current[key]}):
            marker = f"# agent-code-toolkit MCP {name}"
            def block(entry):
                return (
                    f'{marker} begin\n[mcp_servers."{name}"]\n'
                    f'command = {json.dumps(entry["command"], ensure_ascii=False)}\n'
                    f'args = {json.dumps(entry["args"], ensure_ascii=False)}\n{marker} end\n'
                )
            if name in old:
                previous = block(old[name])
                if updated.count(previous) != 1:
                    raise Refusal(f"Bloco local alterado para {name}. Próximo passo: concilie o bloco sem remover configurações manuais.")
                updated = updated.replace(previous, "", 1)
            if name in current:
                updated = updated.rstrip("\n") + ("\n\n" if updated.strip() else "") + block(current[name])
        tomllib.loads(updated)
        return updated
    if path.suffix == ".jsonc" and raw is not None:
        updated = jsonc_edit(raw, keys, current)
        read_object(updated, jsonc=True)
        return updated
    cursor = data
    for key in keys[:-1]:
        cursor = cursor.setdefault(key, {})
    cursor[keys[-1]] = current
    return encoded(data)


def atomic(path, value, mode):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    if value is None:
        path.unlink(missing_ok=True)
        return
    fd, temp = tempfile.mkstemp(prefix=".act-mcp-", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as stream:
            os.fchmod(stream.fileno(), mode)
            stream.write(value.encode("utf-8"))
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp, path)
    finally:
        Path(temp).unlink(missing_ok=True)


def commit_changes(changes, backups):
    applied = []
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    try:
        for path, before, after, backup in changes:
            if read_target(path) != before:
                raise Refusal(f"Configuração mudou durante a operação: {path.name}. Próximo passo: feche a edição concorrente e repita.")
            mode = stat.S_IMODE(path.stat().st_mode) if before is not None else 0o600
            if before is not None and backup:
                key = hashlib.sha256(os.fsencode(path)).hexdigest()
                atomic(backups / f"{stamp}-{key}.bak", before, 0o600)
            atomic(path, after, mode)
            applied.append((path, before, after, mode))
    except (OSError, ValueError):
        for path, before, after, mode in reversed(applied):
            if read_target(path) == after:
                atomic(path, before, mode)
        raise


def provision_dependencies(prefix, actions, local):
    for action in actions:
        if "image" in action:
            deps.image_ready(action["image"], allow_pull=local is None)
        else:
            deps.install_server(prefix, action, local)


def review_dependencies(ns, plan, prefix):
    if ns.dry_run:
        if ns.json:
            sys.stdout.write(encoded(plan))
        else:
            print("[LOG] Plano de dependências. Próximo passo: revise as origens e reaplique com --yes --approve-deps <SHA-256>.")
            print(encoded(plan), end="")
        return
    if ns.approve_deps is not None and ns.approve_deps != plan["sha256"]:
        raise Refusal("SHA-256 não corresponde ao plano atual. Próximo passo: gere novamente com --dry-run --json e revise.")
    if not ns.yes:
        summary("AVISO", "Confirmação pendente; nenhum download foi iniciado",
                "digite o SHA-256 para aplicar, use --deps-dir para usar insumos locais, ou pressione Enter para adiar")
        print(encoded(plan), end="", file=sys.stderr)
        if input().strip() != plan["sha256"]:
            raise Refusal("Aprovação adiada ou inválida. Próximo passo: revise com --dry-run --json.")
    elif ns.approve_deps is None:
        return
    provision_dependencies(prefix, plan["dependencies"], ns.deps_dir)


def handle(data, ns, names, agents, home, prefix):
    requested = Path(ns.repo).expanduser().resolve()
    # User scope is usable outside Git, but passed repo roots still protect gate inputs.
    context = repo_git(requested, "rev-parse", "--show-toplevel", allowed=(0, 128))
    repo = Path(context.stdout.strip()).resolve() if context.returncode == 0 else None
    if ns.scope == "repo" and repo is None:
        raise Refusal("Checkout Git ausente. Próximo passo: execute na raiz Git ou selecione --scope user.")
    base = repo if ns.scope == "repo" else home
    state_dir = prefix / "share/agent-code-toolkit/state/mcp"
    identify = hashlib.sha256(os.fsencode(str(base) + "\0" + ns.scope)).hexdigest()
    state_file = state_dir / f"{identify}.json"
    reject_links(state_file, prefix)
    state_text = read_target(state_file)
    state = read_object(state_text) if state_text else {}
    targets = {}
    for engine in agents:
        path, boundary = target_for(engine, ns.scope, base, ns.opencode_version)
        reject_links(path, boundary)
        targets.setdefault(path, engine)
    changes = []
    pending = set()
    for path, engine in targets.items():
        if ns.scope == "repo" and repo_git(repo, "ls-files", "--error-unmatch", "--", str(path),
                                                   allowed=(0, 1)).returncode == 0:
            raise Refusal(f"Arquivo versionado: {path.name}. Próximo passo: use escopo de usuário ou um checkout sem o destino versionado.")
        record = state.get(str(path), {"created": False, "entries": {}})
        owned = record["entries"]
        raw = read_target(path)
        try:
            previous, document, keys = native_document(path, raw, engine, ns.opencode_version)
        except (ValueError, TypeError, AttributeError) as exc:
            raise Refusal(f"Configuração inválida em {path.name}. Próximo passo: corrija o formato e repita o diagnóstico.") from exc
        if not isinstance(previous, dict):
            raise Refusal(f"Mapa de MCPs inválido: {path.name}. Próximo passo: corrija o formato nativo.")
        desired = dict(previous)
        for name in names:
            live = previous.get(name)
            managed = owned.get(name)
            # Codex adds per-tool approval tables to an existing server.
            # Verify its managed transport independently of those approvals.
            transport = live
            preserve_approvals = engine == "codex" and isinstance(live, dict) and "tools" in live
            if preserve_approvals and ns.action != "uninstall":
                transport = {key: value for key, value in live.items() if key != "tools"}
            if name in owned and transport != managed:
                raise Refusal(f"Registro alterado ou ausente: {name} em {path.name}. Próximo passo: restaure a entrada gerenciada ou concilie manualmente.")
            if ns.action == "doctor":
                if name not in previous:
                    raise Refusal(f"MCP ausente: {name} em {path.name}. Próximo passo: execute mcp install --dry-run.")
                if name not in owned:
                    raise Refusal(f"MCP não gerenciado: {name} em {path.name}. Próximo passo: revise a configuração manual no agente.")
                if name in GATES:
                    path_config = managed["command"][-1] if engine == "opencode" else managed["args"][-1]
                    new_entry(data, name, engine, ns.scope, prefix, Path(path_config), repo,
                              ns.opencode_version, validate=True)
                elif not deps.ready(deps.location(prefix, deps.requirements(TOOLKIT, name)), name):
                    pending.add(name)
                continue
            if ns.action == "uninstall":
                if name in owned:
                    del owned[name]
                    desired.pop(name, None)
                continue
            if name in previous and name not in owned:
                raise Refusal(f"MCP não gerenciado já existe: {name} em {path.name}. Próximo passo: preserve a entrada manual ou remova-a conscientemente antes de registrar.")
            entry = new_entry(data, name, engine, ns.scope, prefix, ns.gate_config, repo,
                              ns.opencode_version, validate=True, dry_run=ns.dry_run)
            if preserve_approvals and managed:
                if (entry["args"] != managed["args"]
                    or Path(entry["command"]).resolve() != Path(managed["command"]).resolve()):
                    raise Refusal(f"Atualização muda o transporte de {name}. Próximo passo: concilie as aprovações do Codex.")
                continue
            desired[name] = entry
            owned[name] = desired[name]
        if desired == previous:
            continue
        updated = native_render(path, raw, engine, previous, desired, document, keys)
        if ns.action == "install":
            record["created"] = record["created"] or raw is None
            state[str(path)] = record
        if ns.action == "uninstall" and not owned:
            state.pop(str(path), None)
            if record["created"]:
                # Preserve manually added comments and non-MCP settings.
                if engine == "codex":
                    empty = not updated.strip()
                else:
                    empty_object = {keys[0]: {keys[1]: {}} if len(keys) == 2 else {}}
                    empty = (read_object(updated, path.suffix == ".jsonc") == empty_object
                             and ("//" not in updated and "/*" not in updated))
                if empty:
                    updated = None
        changes.append((path, raw, updated, True))
    if changes and ns.scope == "repo" and ns.action == "install":
        gitpath = repo_git(repo, "rev-parse", "--git-path", "info/exclude").stdout.strip()
        exclude = Path(gitpath).absolute() if Path(gitpath).is_absolute() else repo / gitpath
        if exclude.is_symlink():
            raise Refusal("Exclusões Git protegidas por link. Próximo passo: peça ao mantenedor um destino local autorizado.")
        before = read_target(exclude)
        rules = []
        for path, *_ in changes:
            rel = path.relative_to(repo).as_posix()
            evidence = repo_git(repo, "check-ignore", "-v", "--", rel, allowed=(0, 1)).stdout
            # A user negation in .gitignore takes precedence over info/exclude.
            # Refuse rather than write a local configuration Git would expose.
            pattern = evidence.partition("\t")[0].rsplit(":", 1)[-1]
            if pattern.startswith("!"):
                raise Refusal(f"Destino não pode ser excluído do Git: {path.name}. Próximo passo: revise a regra de inclusão do checkout ou use --scope user.")
            rules.append("/" + rel)
        missing = [rule for rule in dict.fromkeys(rules) if rule not in (before or "").splitlines()]
        if missing:
            changes.insert(0, (exclude, before, (before or "").rstrip("\n") + "\n" + "\n".join(missing) + "\n", False))
    if changes:
        changes.append((state_file, state_text, encoded(state) if state else None, False))
        reject_links(state_dir / "backups", prefix)
    profile = None
    if ns.action == "install":
        profile = private_profile(ns.gate_config, repo) if names[0] in GATES else None
        if ns.deps_dir and repo and (ns.deps_dir.is_relative_to(repo) or repo.is_relative_to(ns.deps_dir)):
            raise Refusal("Insumos locais cruzam o checkout. Próximo passo: use uma árvore confiável e separada.")
        plan = {"version": 1, "scope": ns.scope, "repo": str(repo) if repo else None,
                "prefix": str(prefix), "agents": sorted(agents), "opencode_version": ns.opencode_version,
                "targets": sorted(str(path) for path in targets),
                "acquisition": "local" if ns.deps_dir else "network",
                "local_dir": str(ns.deps_dir) if ns.deps_dir else None,
                "profile_sha256": deps.fingerprint(profile) if profile else None,
                "dependencies": [deps.plan_action(TOOLKIT, name, profile) for name in sorted(names)]}
        plan["sha256"] = deps.fingerprint(plan)
        review_dependencies(ns, plan, prefix)
    if changes and not ns.dry_run:
        if ns.action == "install" and profile and private_profile(ns.gate_config, repo) != profile:
            raise Refusal("Perfil mudou durante a aprovação. Próximo passo: gere e revise o novo plano.")
        commit_changes(changes, state_dir / "backups")
    if ns.action == "doctor" and pending:
        if ns.require_ready:
            raise Refusal(f"Dependências MCP ausentes: {', '.join(sorted(pending))}. Próximo passo: aplique o plano MCP aprovado.")
        summary("AVISO", f"Registro presente; dependências ainda não confirmadas: {', '.join(sorted(pending))}",
                "prepare o SHA-256 do plano e valide a conexão no cliente")
    elif ns.action == "doctor":
        summary("LOG", f"Registro conferido em {len(targets)} destino(s)",
                "valide a conexão no cliente se precisar confirmar execução real")
    else:
        action = "execute mcp doctor com a mesma seleção"
        if ns.action == "install" and (ns.dry_run or ns.yes and ns.approve_deps is None):
            action = "revise o plano e use --yes --approve-deps <SHA-256> para preparar dependências"
        summary("LOG", f'{"Simulação" if ns.dry_run else "Registro local"}: {len(targets)} destino(s), {len(changes)} alteração(ões)', action)


def cli(argv):
    if argv[:1] == ["_launch"] and len(argv) == 3 and argv[1] in GATES:
        gate_launch(argv[1], Path(argv[2]))
        return 2
    if argv[:1] == ["_launch-tool"] and len(argv) == 4 and argv[1] in deps.UPSTREAM and argv[3] in ("agent", "copilot-cli"):
        deps.launch_server(Path(argv[2]), deps.requirements(TOOLKIT, argv[1]), argv[3])
        return 0
    parser = Parser(description="Registro local de MCP. Próximo passo: use list para consultar o catálogo.")
    parser.add_argument("action", choices=("list", "install", "doctor", "uninstall"))
    parser.add_argument("--agents", help="lista CSV: " + ",".join(ENGINES))
    parser.add_argument("--servers", help="IDs separados por vírgula; um gate próprio por operação")
    parser.add_argument("--scope", choices=("repo", "user"), default="repo")
    parser.add_argument("--repo", default=os.getcwd())
    parser.add_argument("--prefix", default=os.getenv("PREFIX", str(Path.home() / ".local")))
    parser.add_argument("--gate-config", type=Path)
    parser.add_argument("--opencode-version", choices=("1", "2"), default="2")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--require-ready", action="store_true", help="doctor falha se algum runtime MCP estiver ausente")
    parser.add_argument("--yes", action="store_true")
    parser.add_argument("--approve-deps", metavar="SHA-256", help="autoriza somente as dependências do plano revisado")
    parser.add_argument("--deps-dir", type=Path, help="árvore local verificada, sem aquisição pela rede")
    ns = parser.parse_args(argv)
    if ((ns.approve_deps is not None and (ns.action != "install" or ns.dry_run))
        or (ns.deps_dir is not None and (ns.action != "install" or ns.yes and not ns.dry_run and ns.approve_deps is None))):
        raise Refusal("Opções de aprovação incompatíveis. Próximo passo: planeje com --dry-run e aplique com --yes --approve-deps.")
    if ns.approve_deps is not None and (not ns.yes or not deps.HEX.fullmatch(ns.approve_deps)):
        raise Refusal("Aprovação exige --yes e SHA-256 válido. Próximo passo: copie o hash da saída de --dry-run --json.")
    if ns.deps_dir is not None and (not ns.deps_dir.is_absolute() or ns.deps_dir.resolve() != ns.deps_dir or not ns.deps_dir.is_dir()):
        raise Refusal("Dependências locais inválidas. Próximo passo: use um diretório absoluto, existente e sem links.")
    data = catalog()
    names = list(dict.fromkeys((ns.servers or "").split(","))) if ns.servers else []
    agents = list(dict.fromkeys((ns.agents or "").split(","))) if ns.agents else []
    for name in names:
        if name not in GATES and name not in data["third_party"]:
            safe = name if re.fullmatch(r"[A-Za-z0-9_-]{1,64}", name) else "inválido"
            raise Refusal(f"Servidor desconhecido: {safe}. Próximo passo: consulte mcp list.")
    if ns.action == "list":
        if names:
            data["resources"] = [r for r in data["resources"] if r["server"] in names]
            data["third_party"] = {name: v for name, v in data["third_party"].items() if name in names}
        if ns.json:
            sys.stdout.write(encoded(data))
            summary("LOG", f'{len(data["resources"])} ferramenta(s) própria(s)', "selecione os servidores para mcp install --dry-run")
        else:
            print(inventory_markdown(data).rstrip())
        return 0
    if not names or not agents or any(agent not in ENGINES for agent in agents):
        raise Refusal("Seleção de servidores e agentes ausente ou inválida. Próximo passo: passe --agents e --servers do catálogo.")
    if any(name in GATES for name in names) and len(names) != 1:
        raise Refusal("Gate precisa de seleção individual. Próximo passo: registre um gate por chamada.")
    interactive = ns.action == "install" and sys.stdin.isatty() and sys.stderr.isatty()
    if ns.action in ("install", "uninstall") and not (ns.yes or ns.dry_run or interactive):
        raise Refusal("Nenhuma configuração foi escrita. Próximo passo: revise com --dry-run ou aplique com --yes.")
    home = Path.home().resolve()
    raw_prefix = Path(ns.prefix).expanduser().absolute()
    prefix = raw_prefix.resolve()
    if raw_prefix.is_symlink() or prefix in (Path("/"), home):
        raise Refusal("Prefixo inseguro. Próximo passo: forneça um subdiretório dedicado sem symlinks.")
    handle(data, ns, names, agents, home, prefix)
    return 0


def inventory_markdown(data, *, terminal=True):
    lines = (["[LOG] Inventário de MCP. Próximo passo: selecione os servidores com mcp install --dry-run.", ""] if terminal else [])
    lines += ["| Recurso | Entradas | Saídas | Produto |", "| --- | --- | --- | --- |"]
    for row in data["resources"]:
        inputs = ", ".join(f'`{p["name"]}` ({p["type"]}' +
                           (", obrigatório)" if p["required"] else f', padrão `{json.dumps(p["default"])}`)')
                           for p in row["inputs"]) or "`{}` (sem argumentos MCP)"
        if row["operator_inputs"]:
            inputs += "; plano: " + ", ".join(row["operator_inputs"])
        outputs = ", ".join(f"`{name}`" for name in row["outputs"])
        lines.append(f'| `{row["resource"]}` | {inputs} | {outputs} | {row["product"]} |')
    if terminal:
        lines += ["", "Terceiros: " + (", ".join(sorted(data["third_party"])) or "nenhum")]
    return "\n".join(lines) + "\n"


def main():
    try:
        return cli(sys.argv[1:])
    except (Refusal, deps.DependencyError) as exc:
        print(f"[ERRO] {exc}", file=sys.stderr)
    except (OSError, ValueError, LookupError, TypeError, subprocess.SubprocessError, RecursionError,
            EOFError, KeyboardInterrupt, tarfile.TarError, BadZipFile):
        summary("ERRO", "Operação de MCP não concluída", "confira o inventário, o perfil e as permissões; repita com --dry-run")
    return 2


if __name__ == "__main__":
    sys.exit(main())
