"""Check the global Codex hook registration and both managed policy roots."""

import json
import shlex
import sys
from pathlib import Path


def main() -> int:
    prefix = Path(sys.argv[1])
    codex = Path.home() / ".codex"
    guard = str(prefix / "bin/mantis-guard")
    try:
        hooks = json.loads((codex / "hooks.json").read_text())["hooks"]
        for event, phase in (("PreToolUse", "pre"), ("PostToolUse", "post")):
            expected = [guard, "--phase", phase, "--format", "codex"]
            found = any(
                shlex.split(hook.get("command", "")) == expected
                for group in hooks[event]
                for hook in group["hooks"]
            )
            if not found:
                raise ValueError(event)
        for path in (codex, Path.home() / ".config/orca"):
            if not (path / ".ls-lint.yml").is_file():
                raise OSError(path)
        if not (codex / "AGENTS.md").is_file():
            raise OSError(codex / "AGENTS.md")
    except (OSError, ValueError, KeyError, TypeError):
        print("Hooks MANTIS, AGENTS.md ou políticas globais ausentes ou inválidos.", file=sys.stderr)
        return 1
    print("PreToolUse, PostToolUse, AGENTS.md e políticas globais presentes.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
