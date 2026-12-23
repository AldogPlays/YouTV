"""Recover validated settings without reassigning history or Media pools."""
import re

import configuration
import downloads
import library
import preferences
import recovery
import youtube_session
from . import notifications, sources


def validate(backup):
    values = backup.get("preferences")
    if (backup.keys() != {"version", "channels", "preferences", "excluded", "identities"}
            or type(backup["version"]) is not int or backup["version"] != 1
            or not isinstance(values, dict) or values.keys() != recovery.defaults().keys()):
        raise ValueError("Choose a supported YouTV backup.")
    preferences.validate_policy(values)
    configuration.validate_programming(values)
    excluded = backup["excluded"]
    if not isinstance(excluded, list) or any(
            not isinstance(v, str) or not library.ID.fullmatch(v) for v in excluded):
        raise ValueError("Invalid excluded Episode IDs.")
    channels = backup["channels"]
    configuration.validate(channels)
    ids = backup["identities"]
    if (not isinstance(ids, dict) or ids.keys() != {str(c["number"]) for c in channels}
            or not all(isinstance(v, str) and re.fullmatch("[a-f0-9]{32}", v) for v in ids.values())
            or len(set(ids.values())) != len(ids)):
        raise ValueError("Invalid Channel identities.")
    for channel in channels:
        urls = channel["sources"]
        if len({sources.normalize(url) for url in urls}) != len(urls):
            raise ValueError("Duplicate Source in backup.")


def restore(root, backup):
    validate(backup)
    disconnected = []
    if youtube_session.status()["state"] != "connected":
        disconnected.append("YouTube")
    if not notifications.enabled():
        disconnected.append("Discord")
    with configuration.edit(root, with_db=True) as (channels, db):
        current = recovery.identities(db, channels)
        incoming = backup["identities"]
        for number, identity in incoming.items():
            if current.get(number) != identity and (number in current or identity in current.values()
                    or (root / number / "history.sqlite3").exists()
                    or db.execute("SELECT 1 FROM pool WHERE channel=?", (number,)).fetchone()):
                raise ValueError("Channel number or history belongs to a different Channel.")
        extra = [c for c in channels if str(c["number"]) not in incoming]
        channels[:] = backup["channels"] + extra
        recovery.write(db, "channel_ids", current | incoming)
        recovery.write(db, "preferences", recovery.read(db, "preferences") | backup["preferences"])
        recovery.write(db, "exclusions", {"videos": backup["excluded"]})
    downloads.wake.set()
    return {"disconnected": disconnected}
