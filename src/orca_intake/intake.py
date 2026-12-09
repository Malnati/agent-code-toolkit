"""Metadata-only intake for a trusted Orca adapter; not a Codex hook."""

import os
import re
import sqlite3
import stat
from collections.abc import Callable
from contextlib import closing
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

_TOKEN = re.compile(r"[a-zA-Z0-9_-]{1,160}")
_REFERENCE = re.compile(r"object:[a-zA-Z0-9_-]{1,160}")
_FINGERPRINT = re.compile(r"[0-9a-f]{64}")
_PARENT = re.compile(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}")
_DERIVED = frozenset({"attachment", "handoff", "callback"})
_KINDS = _DERIVED | {"new_session", "resume"}
_CREATE = """
CREATE TABLE IF NOT EXISTS intake (
    request_id TEXT PRIMARY KEY NOT NULL,
    schema_version INTEGER NOT NULL CHECK (schema_version = 1),
    origin TEXT NOT NULL,
    session_id TEXT NOT NULL,
    source_event_id TEXT NOT NULL,
    workspace_id TEXT NOT NULL,
    kind TEXT NOT NULL,
    recorded_at TEXT NOT NULL,
    content_ref TEXT NOT NULL,
    content_fingerprint TEXT NOT NULL,
    parent_request_id TEXT REFERENCES intake(request_id),
    UNIQUE (origin, session_id, source_event_id)
)
"""
# Fixed queries; identifiers and values never enter SQL text.
_LOOKUP = """
SELECT request_id, schema_version, workspace_id, kind, content_ref,
       content_fingerprint, parent_request_id
FROM intake WHERE origin = ? AND session_id = ? AND source_event_id = ?
"""
_INSERT = """
INSERT INTO intake (
    request_id, origin, session_id, source_event_id, schema_version, workspace_id,
    kind, content_ref, content_fingerprint, parent_request_id, recorded_at
) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
"""


class IntakeError(Exception):
    """Sanitized rejection. Never contains event fields or database internals."""


@dataclass(frozen=True, slots=True)
class Context:
    """Provided by the trusted adapter, not decoded from prompt parameters."""

    origin: str
    session_id: str
    workspace_id: str


@dataclass(frozen=True, slots=True)
class Event:
    """Metadata for one immutable object in the adapter's protected store."""

    schema_version: int
    source_event_id: str
    kind: str
    content_ref: str
    content_fingerprint: str
    parent_request_id: str | None = None


@dataclass(frozen=True, slots=True)
class Receipt:
    request_id: str
    inserted: bool


class Journal:
    """At-most-once admission. A receipt does not prove downstream delivery."""

    def __init__(self, private_directory: Path):
        self.directory = private_directory

    def _database(self) -> Path:
        root = self.directory
        owner = os.geteuid()
        directory = root.lstat()
        if (not stat.S_ISDIR(directory.st_mode) or root.resolve(strict=True) != root
                or directory.st_uid != owner or directory.st_mode & 0o077):
            raise IntakeError("storage_not_private")
        path = root / "intake.sqlite3"
        try:
            descriptor = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        except FileExistsError:
            pass
        else:
            os.close(descriptor)
        info = path.lstat()
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != owner
                or info.st_mode & 0o077 or info.st_nlink != 1):
            raise IntakeError("storage_not_private")
        return path

    def capture(self, context: Context, event: Event) -> Receipt:
        """Commit before returning a new admission; repeated events never re-arm it."""
        _validate(context, event)
        key = (context.origin, context.session_id, event.source_event_id)
        identity = (event.schema_version, context.workspace_id, event.kind, event.content_ref,
                    event.content_fingerprint, event.parent_request_id)
        try:
            with closing(sqlite3.connect(self._database(), timeout=5)) as db, db:
                db.execute("PRAGMA foreign_keys = ON")
                db.execute("PRAGMA synchronous = EXTRA")
                db.execute("BEGIN IMMEDIATE")
                db.execute(_CREATE)
                previous = db.execute(_LOOKUP, key).fetchone()
                if previous is not None:
                    if previous[1:] != identity:
                        raise IntakeError("event_conflict")
                    return Receipt(previous[0], False)
                _check_parent(db, context, event)
                request_id = str(uuid4())
                recorded_at = datetime.now(UTC).isoformat().replace("+00:00", "Z")
                db.execute(_INSERT, (request_id, *key, *identity, recorded_at))
                return Receipt(request_id, True)
        except (OSError, sqlite3.Error):
            raise IntakeError("persistence_failed") from None

    def deliver(self, context: Context, event: Event, consumer: Callable[[Receipt], None]) -> Receipt:
        receipt = self.capture(context, event)
        if receipt.inserted:
            consumer(receipt)
        return receipt


def _validate(context: Context, event: Event) -> None:
    identifiers = (context.origin, context.session_id, context.workspace_id, event.source_event_id)
    if (type(event.schema_version) is not int or event.schema_version != 1
            or any(not isinstance(value, str) or not _TOKEN.fullmatch(value) for value in identifiers)
            or not isinstance(event.kind, str) or event.kind not in _KINDS
            or not isinstance(event.content_ref, str) or not _REFERENCE.fullmatch(event.content_ref)
            or not isinstance(event.content_fingerprint, str)
            or not _FINGERPRINT.fullmatch(event.content_fingerprint)):
        raise IntakeError("invalid_envelope")
    parent = event.parent_request_id
    if parent is not None and (not isinstance(parent, str) or not _PARENT.fullmatch(parent)):
        raise IntakeError("invalid_parent")
    if (event.kind in _DERIVED and parent is None) or (event.kind == "new_session" and parent is not None):
        raise IntakeError("invalid_parent")


def _check_parent(db: sqlite3.Connection, context: Context, event: Event) -> None:
    if event.parent_request_id is None:
        return
    parent = db.execute(
        "SELECT workspace_id, session_id FROM intake WHERE request_id = ?",
        (event.parent_request_id,),
    ).fetchone()
    if (parent is None or parent[0] != context.workspace_id
            or (event.kind != "handoff" and parent[1] != context.session_id)):
        raise IntakeError("invalid_parent")
