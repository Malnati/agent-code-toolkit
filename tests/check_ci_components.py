"""Exercise generated component invocations without installing external tools."""

import os
import runpy
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

check = runpy.run_path(sys.argv.pop(1))["check"]


class ComponentTests(unittest.TestCase):
    def test_shared_python_environment_and_django_key(self):
        with tempfile.TemporaryDirectory() as temp, patch.dict(os.environ):
            root = Path(temp)
            (root / "api").mkdir()
            os.environ.pop("DJANGO_SECRET_KEY", None)
            calls = []

            def record(label, command, cwd):
                if label == "django-check":
                    self.assertTrue(os.environ.get("DJANGO_SECRET_KEY"))
                calls.append((label, command, cwd))

            with patch.dict(check.__globals__, run=record):
                check(root, [
                    {"path": ".", "profiles": ["python"], "uv_root": ".", "checks": ["basedpyright"]},
                    {"path": "api", "profiles": ["python", "django"], "uv_root": ".", "checks": ["django-check"]},
                ])
            self.assertEqual(os.environ["UV_PROJECT_ENVIRONMENT"], str(root / ".venv"))
            self.assertEqual([call[0] for call in calls], ["ls-lint", "uv sync", "basedpyright", "django-check"])
            self.assertEqual(calls[-1][1][0], root / ".venv/bin/python")

    def test_explicit_python_files_still_respect_project_exclusions(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            path = root / "migration.py"
            path.touch()
            calls = []
            with patch.dict(check.__globals__, run=lambda *args: calls.append(args)):
                check(root, [{"path": ".", "profiles": ["python"], "checks": ["ruff"]}])
            self.assertEqual(calls[-1][1], ["ruff", "check", "--force-exclude", "--", path])

    def test_shared_lock_runs_prettier_once_from_ignore_file_directory(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            binary = root / "node_modules/.bin/prettier"
            binary.parent.mkdir(parents=True)
            binary.touch()
            (root / "module").mkdir()
            calls = []
            with patch.dict(check.__globals__, run=lambda *args: calls.append(args)):
                check(root, [{"path": path, "profiles": ["typescript"], "npm_root": ".", "checks": ["prettier"]}
                             for path in (".", "module")])
            self.assertEqual([call[0] for call in calls], ["ls-lint", "npm ci", "prettier"])
            self.assertEqual(calls[-1], ("prettier", [binary, "--check", "."], root))


if __name__ == "__main__":
    unittest.main()
