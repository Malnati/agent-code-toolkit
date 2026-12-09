import sqlite3
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path
from threading import Barrier

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src" / "orca_intake"))

from intake import Context, Event, IntakeError, Journal


class IntakeTests(unittest.TestCase):
    kinds = ("new_session", "resume", "attachment", "handoff", "callback")

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        self.context = Context("desktop", "session-1", "workspace-1")
        self.source = Event(1, "root", "new_session", "object:root", "a" * 64)
        self.journal = Journal(self.root)
        self.parent = self.journal.capture(self.context, self.source).request_id

    def event(self, kind):
        parent = self.parent if kind in ("attachment", "handoff", "callback") else None
        return Event(1, kind, kind, "object:fixture", "b" * 64, parent)

    def test_capture_precedes_delivery_and_replay_does_not_dispatch(self):
        observed = []

        def consumer(receipt):
            with sqlite3.connect(self.root / "intake.sqlite3") as reader:
                row = reader.execute(
                    "SELECT kind, parent_request_id, recorded_at FROM intake WHERE request_id = ?",
                    (receipt.request_id,),
                ).fetchone()
            self.assertIsNotNone(row)
            self.assertTrue(row[2].endswith("Z"))
            observed.append(row[:2])

        for kind in self.kinds:
            with self.subTest(kind=kind):
                event = self.event(kind)
                first = self.journal.deliver(self.context, event, consumer)
                replay = Journal(self.root).deliver(self.context, event, consumer)
                self.assertTrue(first.inserted)
                self.assertFalse(replay.inserted)
                self.assertEqual(first.request_id, replay.request_id)
                self.assertEqual(observed[-1], (kind, event.parent_request_id))
                for divergent in (
                    replace(event, content_fingerprint="c" * 64),
                    replace(event, content_ref="object:other"),
                ):
                    with self.assertRaisesRegex(IntakeError, "event_conflict"):
                        self.journal.deliver(self.context, divergent, consumer)
        self.assertEqual(len(observed), len(self.kinds))

    def test_derived_events_require_parent_in_the_authorized_workspace(self):
        for kind in ("attachment", "handoff", "callback"):
            event = self.event(kind)
            for context, parent in (
                (self.context, None),
                (self.context, "00000000-0000-4000-8000-000000000000"),
                (replace(self.context, workspace_id="other-workspace"), self.parent),
            ):
                with (
                    self.subTest(kind=kind, parent=parent, context=context),
                    self.assertRaisesRegex(IntakeError, "invalid_parent"),
                ):
                    self.journal.deliver(context, replace(event, parent_request_id=parent),
                                         lambda _: self.fail("delivered"))
        with self.assertRaisesRegex(IntakeError, "invalid_parent"):
            self.journal.capture(replace(self.context, session_id="session-2"), self.event("attachment"))
        self.assertTrue(self.journal.capture(replace(self.context, session_id="session-2"),
                                             self.event("handoff")).inserted)

    def test_persistence_failure_never_dispatches(self):
        with sqlite3.connect(self.root / "intake.sqlite3") as connection:
            connection.execute("CREATE TRIGGER fail_insert BEFORE INSERT ON intake "
                               "BEGIN SELECT RAISE(ABORT, 'fixture failure'); END")
        for kind in self.kinds:
            with self.subTest(kind=kind), self.assertRaisesRegex(IntakeError, "persistence_failed"):
                self.journal.deliver(self.context, self.event(kind), lambda _: self.fail("delivered"))

    def test_concurrent_replay_only_one_consumer(self):
        for kind in self.kinds:
            barrier = Barrier(2)
            calls = []
            event = self.event(kind)

            def attempt(gate, source, consumer):
                gate.wait(timeout=5)
                return Journal(self.root).deliver(self.context, source, consumer)

            with self.subTest(kind=kind), ThreadPoolExecutor(max_workers=2) as pool:
                futures = [pool.submit(attempt, barrier, event, calls.append) for _ in range(2)]
                receipts = [future.result(timeout=10) for future in futures]
                self.assertEqual(len(calls), 1)
                self.assertEqual({receipt.request_id for receipt in receipts}, {calls[0].request_id})
                self.assertEqual(sum(receipt.inserted for receipt in receipts), 1)

    def test_rejected_transport_is_not_retried_under_same_event_id(self):
        def delivery_unknown(_):
            raise RuntimeError("fixture transport outcome unknown")

        event = self.event("resume")
        with self.assertRaises(RuntimeError):
            self.journal.deliver(self.context, event, delivery_unknown)
        self.assertFalse(self.journal.deliver(self.context, event,
                                              lambda _: self.fail("replayed")).inserted)

    def test_storage_must_be_private_and_cannot_be_a_link(self):
        public = self.root / "public"
        public.mkdir(mode=0o755)
        public.chmod(0o755)
        alias = self.root / "alias"
        alias.symlink_to(self.root, target_is_directory=True)
        other = self.root / "other"
        other.mkdir(mode=0o700)
        (other / "intake.sqlite3").symlink_to(self.root / "intake.sqlite3")
        for path in (public, alias, other):
            with self.subTest(path=path.name), self.assertRaisesRegex(IntakeError, "storage_not_private"):
                Journal(path).deliver(self.context, self.source, lambda _: self.fail("delivered"))

    def test_malformed_inputs_never_dispatch(self):
        for event in (
            replace(self.source, schema_version=True),
            replace(self.source, schema_version=2),
            replace(self.source, kind="other"),
            replace(self.source, content_ref="raw prompt fixture"),
            replace(self.source, content_fingerprint="raw prompt fixture"),
        ):
            with self.subTest(event=event), self.assertRaisesRegex(IntakeError, "invalid_envelope"):
                self.journal.deliver(self.context, event, lambda _: self.fail("delivered"))


if __name__ == "__main__":
    unittest.main()
