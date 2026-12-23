"""Portable configuration. Only explicitly public preferences enter a backup."""
import secrets
import json

import preferences


def read(db, key):
    row = db.execute("SELECT value FROM configuration WHERE key=?", (key,)).fetchone()
    return json.loads(row[0]) if row else {}


def defaults():
    return preferences.PRESETS["Conservative"] | preferences.POLICY | dict(height=1080, freshness=2)


def write(db, key, value):
    db.execute("INSERT OR REPLACE INTO configuration VALUES (?, ?)", (key, json.dumps(value, allow_nan=False)))


def identities(db, channels):
    saved = read(db, "channel_ids")
    ids = {str(c["number"]): saved.get(str(c["number"])) or secrets.token_hex(16) for c in channels}
    if saved != ids:
        write(db, "channel_ids", ids)
    return ids


def snapshot(db, channels):
    saved = read(db, "preferences")
    values = {k: saved.get(k, v) for k, v in defaults().items()}
    return dict(version=1, identities=identities(db, channels), channels=channels, preferences=values,
                excluded=read(db, "exclusions").get("videos", []))


def archive(db, before, channels):
    if before == snapshot(db, channels):
        return
    db.execute("INSERT INTO backups (created, document) VALUES (unixepoch(), ?)",
               (json.dumps(before, allow_nan=False),))
    db.execute("DELETE FROM backups WHERE id NOT IN (SELECT id FROM backups ORDER BY id DESC LIMIT 10)")


def list_backups(db):
    return [dict(r) for r in db.execute("SELECT id, created FROM backups ORDER BY id DESC")]


def previous(db, key):
    row = db.execute("SELECT document FROM backups WHERE id=?", (key,)).fetchone()
    if row is None:
        raise ValueError("Backup unavailable. Refresh the list and try again.")
    return json.loads(row[0])
