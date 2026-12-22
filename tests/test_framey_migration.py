"""Validate the Framey intervention in disposable Git checkouts."""

import runpy
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
MIGRATION = ROOT / "scripts/migrate-framey-drafts.py"


class FrameyMigrationTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.draft = self.root / "docs/team/draft"
        self.draft.mkdir(parents=True)
        self.old = self.draft / "old_draft.md"
        self.new = self.draft / "old-draft.md"
        self.readme = self.draft / "README.md"
        self.html = self.draft / "other_draft.html"
        self.outside = self.root / "outside.md"
        self.policy = self.root / ".ls-lint.yml"
        self.old.write_bytes(b"original\r\n")
        self.readme.write_bytes(b"[link](./old_draft.md#section)\r\n[html]: other_draft.html\n")
        self.html.write_bytes(b'<a href="old%5Fdraft.md?q=x#section">ref</a>')
        self.outside.write_bytes(b"https://example.org/docs/team/draft/old_draft.md")
        self.git("init", "-q")
        self.git("add", ".")
        self.old.write_bytes(b"existing user edit\r\n")
        self.old.chmod(0o755)
        self.index = self.root / ".git/index"
        self.initial_index = self.index.read_bytes()
        functions = runpy.run_path(str(MIGRATION))
        self.plan = functions["make_plan"]
        self.apply = functions["apply"]
        self.error = functions["MigrationError"]
        self.check = Mock()

    def git(self, *args):
        subprocess.run(
            ["/usr/bin/git", *args], cwd=self.root, stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True,
        )

    def before(self):
        return {path: path.read_bytes() for path in self.draft.iterdir()}

    def assert_restored(self, original):
        self.assertEqual(self.before(), original)
        self.assertEqual(self.old.stat().st_mode & 0o777, 0o755)
        self.assertFalse(self.policy.exists())
        self.assertEqual(self.index.read_bytes(), self.initial_index)

    def test_preview_apply_and_repeat(self):
        original = self.before()
        plan = self.plan(self.root)
        self.assert_restored(original)
        self.assertEqual(len(plan.renames), 2)
        self.apply(self.root, plan.digest, self.check)
        self.check.assert_called_once_with(self.root)
        self.assertEqual(self.new.read_bytes(), original[self.old])
        self.assertEqual(self.new.stat().st_mode & 0o777, 0o755)
        self.assertEqual(self.readme.read_bytes(), b"[link](./old-draft.md#section)\r\n[html]: other-draft.html\n")
        self.assertEqual(
            (self.draft / "other-draft.html").read_bytes(),
            b'<a href="old-draft.md?q=x#section">ref</a>',
        )
        self.assertIn(b"docs/team/draft:", self.policy.read_bytes())
        self.assertEqual(self.outside.read_bytes(), b"https://example.org/docs/team/draft/old_draft.md")
        self.assertEqual(self.index.read_bytes(), self.initial_index)
        repeat = self.plan(self.root)
        self.assertFalse(repeat.changes)
        self.apply(self.root, repeat.digest, self.check)
        self.assertEqual(self.check.call_count, 2)

    def test_collisions_and_symlinks_abort_preview(self):
        self.new.touch()
        with self.assertRaisesRegex(self.error, "colisão"):
            self.plan(self.root)
        self.new.unlink()
        self.new.symlink_to(self.old)
        with self.assertRaisesRegex(self.error, "simbólico"):
            self.plan(self.root)
        self.assertFalse(self.policy.exists())

    def test_outside_reference_and_existing_policy_abort_preview(self):
        self.outside.write_bytes(b"[link](docs/team/draft/old_draft.md)")
        with self.assertRaisesRegex(self.error, "fora do escopo"):
            self.plan(self.root)
        self.outside.write_bytes(b"")
        self.policy.write_bytes(b"custom policy")
        with self.assertRaisesRegex(self.error, "política existente"):
            self.plan(self.root)
        self.assertEqual(self.policy.read_bytes(), b"custom policy")

    def test_edits_and_index_changes_make_preview_stale(self):
        first = self.plan(self.root).digest
        self.readme.write_bytes(b"new edit")
        with self.assertRaisesRegex(self.error, "prévia"):
            self.apply(self.root, first, self.check)
        second = self.plan(self.root).digest
        self.git("add", "docs/team/draft/README.md")
        with self.assertRaisesRegex(self.error, "prévia"):
            self.apply(self.root, second, self.check)
        self.check.assert_not_called()
        self.assertFalse(self.policy.exists())

    def test_partial_write_and_validator_failures_restore_files(self):
        original = self.before()
        digest = self.plan(self.root).digest
        link = Path.hardlink_to

        def fail_second(path, source):
            if path == self.new:
                raise OSError("PRIVATE_FIXTURE")
            return link(path, source)

        with patch.object(Path, "hardlink_to", autospec=True, side_effect=fail_second):
            with self.assertRaisesRegex(self.error, "restaurados"):
                self.apply(self.root, digest, self.check)
        self.check.assert_not_called()
        self.assert_restored(original)
        self.check.side_effect = self.error("Falha na validação")
        with self.assertRaisesRegex(self.error, "restaurados"):
            self.apply(self.root, digest, self.check)
        self.assert_restored(original)

    def test_concurrent_migrations_are_rejected(self):
        digest = self.plan(self.root).digest

        def while_locked(root):
            with self.assertRaisesRegex(self.error, "outra migração"):
                self.apply(root, digest, Mock())

        self.check.side_effect = while_locked
        self.apply(self.root, digest, self.check)
        self.assertTrue(self.new.exists())

    def test_post_validation_detects_outside_change(self):
        original = self.before()
        digest = self.plan(self.root).digest
        self.check.side_effect = lambda root: (root / "outside.md").write_bytes(b"concurrent edit")
        with self.assertRaisesRegex(self.error, "restaurados"):
            self.apply(self.root, digest, self.check)
        self.assert_restored(original)
        self.assertEqual(self.outside.read_bytes(), b"concurrent edit")


if __name__ == "__main__":
    unittest.main()
