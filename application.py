"""Compare saved settings with the last publication attempt and its result."""
from contextlib import contextmanager
import hashlib
import json

import broadcast
import configuration


def revision(channels):
    return hashlib.sha256(json.dumps(channels, sort_keys=True).encode()).hexdigest()


def status(root):
    saved = revision(configuration.load(root))
    try:
        attempt = json.loads((root / ".application.json").read_text())
    except (OSError, ValueError):
        attempt = {}
    if attempt.get("revision") != saved:
        return dict(state="saved", revision=saved, refresh=False)
    return attempt


@contextmanager
def applying(root, channels):
    def record(state):
        data = dict(state=state, revision=revision(channels), refresh=False)
        broadcast.publish(root / ".application.json", json.dumps(data))

    record("pending")
    try:
        yield
    except Exception:
        record("failed")
        raise
    record("applied")
