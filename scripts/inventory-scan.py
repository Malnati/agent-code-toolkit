"""Check generated inventory values against Git before scanning the remaining text."""

import hashlib
import json
import subprocess
import sys
from pathlib import Path


def blob(spec: str) -> bytes:
    return subprocess.check_output(["git", "cat-file", "blob", spec], stdin=subprocess.DEVNULL)


def main() -> None:
    path = Path(sys.argv[1])
    raw = path.read_bytes()
    doc = json.loads(raw)
    # Reject duplicate fields, hidden whitespace and noncanonical encodings.
    if raw != (json.dumps(doc, indent=2) + "\n").encode():
        raise ValueError("Noncanonical inventory")
    pins = json.loads(blob("HEAD:manifest/sources.lock"))["pinned_third_party"]
    if doc["pinned_third_party"] == pins:
        del doc["pinned_third_party"]
    for record in doc["files"]:
        name = record["path"]
        if not name or name.startswith(("/", ":")) or ".." in name.split("/"):
            raise ValueError("Invalid inventory path")
        data = blob(":" + name)
        if record["sha256"] != hashlib.sha256(data).hexdigest() or record["bytes"] != len(data):
            raise ValueError("Stale inventory")
        del record["sha256"]
        if record.get("secret_safety") == "no-secrets":
            del record["secret_safety"]
    # Only the private scan copy changes. All other fields still go to detect-secrets.
    path.write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
