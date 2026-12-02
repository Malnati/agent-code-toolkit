"""Golden File de referencia para novas fatias verticais em src/modules/<dominio>/.

Regras obrigatorias demonstradas neste modelo:
- `from __future__ import annotations` e tipagem estrita (basedpyright strict).
- Imports absolutos (nunca relativos) e uso exclusivo de `pathlib.Path` (nunca `os.path`).
- Contratos explicitos via `dataclass(frozen=True)` e `Protocol`.
- Nenhum side-effect no import e nenhum `print()` (usar `logging`).
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class TemplateRecord:
    record_id: str
    source_path: Path


class TemplateRepository(Protocol):
    def get_by_id(self, record_id: str) -> TemplateRecord | None: ...


class TemplateService:
    def __init__(self, repository: TemplateRepository) -> None:
        self._repository = repository

    def resolve_source_name(self, record_id: str) -> str | None:
        record = self._repository.get_by_id(record_id)
        if record is None:
            logger.debug("Registro nao encontrado: %s", record_id)
            return None
        return record.source_path.name
