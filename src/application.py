"""Compare saved settings with the last publication attempt and its result."""
from contextlib import contextmanager
import hashlib
import json

import broadcast
import configuration
import preferences


def revision(channels):
    return hashlib.sha256(json.dumps(channels, sort_keys=True).encode()).hexdigest()


def status(root):
    saved = revision(preferences.effective(root, configuration.load(root)))
    try:
        attempt = json.loads((root / ".application.json").read_text())
    except (OSError, ValueError):
        attempt = {}
    if attempt.get("revision") != saved:
        return dict(state="saved", revision=saved, refresh=False)
    return dict(attempt, refresh=(root / ".refresh-guide").exists())


@contextmanager
def applying(root, channels):
    def lineup():
        try:
            return json.loads((root / "current/lineup.json").read_text())["channels"]
        except (OSError, ValueError, KeyError):
            return []

    previous = lineup()

    def record(state):
        nonlocal previous
        if state == "applied":
            current = lineup()
            if previous != current:
                (root / ".refresh-guide").touch()
            previous = current
        data = dict(state=state, revision=revision(channels))
        broadcast.publish(root / ".application.json", json.dumps(data))

    record("pending")
    try:
        yield lambda: record("applied")
    except Exception:
        record("failed")
        raise
