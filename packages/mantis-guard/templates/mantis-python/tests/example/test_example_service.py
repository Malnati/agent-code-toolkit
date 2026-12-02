"""Teste unitario de exemplo para a fatia vertical `example`."""
from __future__ import annotations

import unittest
from pathlib import Path

from src.modules.example._template import TemplateRecord, TemplateService


class _InMemoryRepo:
    def __init__(self, items: dict[str, TemplateRecord]) -> None:
        self._items = items

    def get_by_id(self, record_id: str) -> TemplateRecord | None:
        return self._items.get(record_id)


class ExampleServiceTests(unittest.TestCase):
    def test_resolves_filename_from_record(self) -> None:
        repo = _InMemoryRepo({"r1": TemplateRecord("r1", Path("workspace/kb/architecture.md"))})
        service = TemplateService(repo)
        self.assertEqual("architecture.md", service.resolve_source_name("r1"))
        self.assertIsNone(service.resolve_source_name("missing"))


if __name__ == "__main__":
    unittest.main()
