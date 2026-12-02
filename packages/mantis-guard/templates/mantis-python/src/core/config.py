"""Configuracao base compartilhada (src/core)."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class AppPaths:
    root: Path
    workspace_kb: Path

    @classmethod
    def from_root(cls, root: Path) -> AppPaths:
        resolved = root.resolve()
        return cls(root=resolved, workspace_kb=resolved / "workspace" / "kb")
