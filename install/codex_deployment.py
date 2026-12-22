"""Persist and check the VPS policy independently of the active shell."""

import os
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

BASIC = "codex-vps"
DEVELOPMENT = "codex-vps-development"
PROFILES = {BASIC, DEVELOPMENT}
BEGIN = "<!-- BEGIN agent-code-toolkit -->"
END = "<!-- END agent-code-toolkit -->"
MARKER = "<!-- codex-vps-development -->"
ASSET = Path(__file__).parent / "assets/codex/development.md"


def managed_profile() -> str:
    home = os.environ.get("CODEX_HOME")
    rules = (Path(home).expanduser() if home else Path.home() / ".codex") / "AGENTS.md"
    if rules.is_symlink() or not rules.is_file():
        raise ValueError("Invalid policy file")
    text = rules.read_text(encoding="utf-8")
    if text.count(BEGIN) != 1 or text.count(END) != 1:
        raise ValueError("Missing or duplicate managed block")
    block, end, _ = text.partition(BEGIN)[2].partition(END)
    if not end or not block.strip():
        raise ValueError("Invalid managed block")
    policy = ASSET.read_text(encoding="utf-8").strip()
    if not policy:
        raise ValueError("Empty development policy")
    if MARKER not in block:
        if policy in block:
            raise ValueError("Missing development marker")
        return BASIC
    if block.count(MARKER) != 1 or block.count(policy) != 1 or block.partition(MARKER)[2].strip() != policy:
        raise ValueError("Development policy mismatch")
    return DEVELOPMENT


def installed_profile(state: Path) -> str:
    if not state.exists():
        # Older installations only have the managed AGENTS.md block.
        return managed_profile()
    if not state.is_file():
        raise ValueError("Invalid deployment record")
    value = state.read_text(encoding="utf-8").removesuffix("\n")
    if value not in PROFILES:
        raise ValueError("Unknown deployment")
    return value


def save_profile(state: Path, name: str) -> None:
    state.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=state.parent) as directory:
        temporary = Path(directory) / state.name
        _ = temporary.write_text(name + "\n", encoding="utf-8")
        temporary.chmod(0o600)
        _ = temporary.replace(state)


def main(args: list[str]) -> int:
    if len(args) < 2:
        return 2
    state = Path(args[0]) / "share/agent-code-toolkit/state/codex-deployment"
    try:
        if any(path.is_symlink() for path in (state, *state.parents[:3])):
            raise ValueError("Invalid deployment path")
        if args[1:] == ["detect"]:
            print(installed_profile(state))
            return 0
        if len(args) != 3 or args[1] not in {"check", "save"} or args[2] not in PROFILES:
            return 2
        name = args[2]
        if managed_profile() != name:
            raise ValueError("Unexpected active policy")
        if args[1] == "save":
            save_profile(state, name)
        elif installed_profile(state) != name:
            raise ValueError("Deployment record mismatch")
        print(f"[INFORMAÇÃO] Política verificada para {name}. Próximo passo: confira os hooks e MCPs.")
        return 0
    except (OSError, ValueError):
        print("[ERRO] Política de deployment inválida ou indisponível. Próximo passo: revise o perfil e o plano de upgrade.",
              file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
