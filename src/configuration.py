"""One-time upgrade and persistent Channel settings."""
from contextlib import closing, contextmanager
import hashlib
import json
import re
from pathlib import Path
import tomllib

import library
import artwork
import recovery
import eligibility


# The original checkout ships a real two-Channel lineup mounted by Compose.
_BUNDLED = "09844300177753b20c614cd981ad57d5b1217452716a74d9801f5730d906abb3"


@contextmanager
def _writer(root):
    with closing(library.connect(root)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("CREATE TABLE IF NOT EXISTS configuration (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
        db.execute("""CREATE TABLE IF NOT EXISTS backups (
            id INTEGER PRIMARY KEY AUTOINCREMENT, created INTEGER, document TEXT NOT NULL)""")
        yield db


def _read(data):
    try:
        document = tomllib.loads(data.decode("utf-8"))
    except (tomllib.TOMLDecodeError, UnicodeDecodeError):
        raise ValueError("Invalid TOML in Channel configuration") from None
    if set(document) != {"channels"}:
        raise ValueError("Expected a TOML document containing only channels")
    return document["channels"]


def import_toml(root, path):
    save(root, _read(path.read_bytes()))


_SOURCE = re.compile(
    r"https?://(?:www\.|m\.)?youtube\.com/"
    r"(?:(?:@[\w.%-]+|(?:channel|user|c)/[\w.%-]+)(?:/videos)?/?"
    r"|playlist\?list=[A-Za-z0-9_-]+)"
)


def valid_number(number):
    # JSON numeric identifiers must round-trip through browser integers.
    return type(number) is int and 1 <= number < 2**53


def validate(channels):
    if not isinstance(channels, list):
        raise ValueError("Expected a list of Channels")
    numbers = set()
    for index, channel in enumerate(channels, 1):
        if not isinstance(channel, dict) or channel.keys() - {
            "number", "name", "enabled", "sources", "cache_gib", "height", "freshness",
            "filters", "allow_restricted", "description", "group", "logo", "excluded"
        }:
            raise ValueError(f"Invalid settings at Channel entry {index}")
        if type(channel.get("enabled", True)) is not bool:
            raise ValueError(f"Invalid enabled flag at Channel entry {index}")
        number = channel.get("number")
        if not valid_number(number):
            raise ValueError(f"Expected a positive Channel number up to 9007199254740991 at entry {index}")
        if number in numbers:
            raise ValueError(f"Duplicate Channel number {number}")
        numbers.add(number)
        name = channel.get("name")
        if not isinstance(name, str) or not name.strip() or not name.isprintable():
            raise ValueError(f"Channel {number} needs a name")
        if "logo" in channel:
            channel["logo"] = artwork.logo(channel["logo"])
        group = channel.get("group", "")
        if not isinstance(group, str) or len(group) > 80 or not group.isprintable() or '"' in group:
            raise ValueError("Enter a group of up to 80 characters without double quotes or controls.")
        description = channel.get("description", "")
        if (not isinstance(description, str) or len(description) > 1000
                or not description.replace("\n", "").isprintable()):
            raise ValueError("Enter a description of up to 1000 characters without controls.")
        sources = channel.get("sources")
        if not isinstance(sources, list) or not all(
            isinstance(source, str) and _SOURCE.fullmatch(source) for source in sources
        ):
            raise ValueError(f"Channel {number} needs YouTube Creator or playlist URLs")
        if len(sources) != len(set(sources)):
            raise ValueError(f"Duplicate Source for Channel {number}")
        eligibility.validate(channel)
        validate_programming(channel, f"Channel {number}")


def validate_programming(values, label="Channel defaults"):
    height = values.get("height", 1080)
    if type(height) is not int or height not in (720, 1080):
        raise ValueError(f"Choose a broadcast target of 720p or 1080p for {label}.")
    freshness = values.get("freshness", 2)
    if type(freshness) not in (int, float) or not 1 <= freshness <= 10:
        raise ValueError(f"Set Freshness between 1× and 10× for {label}.")
    budget = values.get("cache_gib", 10)
    if type(budget) not in (int, float) or not 0 < budget <= 10000:
        raise ValueError(f"Enter a positive Cache budget up to 10000 GiB for {label}.")


def _store(db, channels):
    validate(channels)
    reserved = {r[0] for r in db.execute("SELECT channel FROM deletions")}
    for channel in channels:
        if channel["number"] in reserved:
            raise ValueError("Channel number reserved for cleanup or retained data. Choose another number.")
    recovery.identities(db, channels)
    db.execute("INSERT OR REPLACE INTO configuration VALUES('channels', ?)",
               (json.dumps(channels, allow_nan=False),))


def scheduling_state(db):
    return dict(db.execute("""SELECT key,value FROM configuration
                            WHERE key IN ('channels','preferences','exclusions')"""))


def snapshot(root):
    with _writer(root) as db:
        return scheduling_state(db)


def load(root, legacy=Path("channels.toml")):
    """Read the active lineup. Even an empty lineup marks migration complete."""
    with _writer(root) as db:
        return _load(db, root, legacy)


@contextmanager
def edit(root, *, with_db=False):
    """Validate and commit one read-modify-write operation on the lineup."""
    with _writer(root) as db:
        channels = _load(db, root, Path("channels.toml"))
        before = recovery.snapshot(db, recovery.read(db, "channels"))
        yield (channels, db) if with_db else channels
        _store(db, channels)
        recovery.archive(db, before, channels)


def _load(db, root, legacy):
    row = db.execute("SELECT value FROM configuration WHERE key='channels'").fetchone()
    if row:
        return json.loads(row[0])
    channels = []
    if legacy.is_file():
        data = legacy.read_bytes()
        if (hashlib.sha256(data).hexdigest() != _BUNDLED
                or (root / "current").exists() or any(root.glob("[0-9]*"))
                or db.execute("SELECT 1 FROM scans UNION ALL SELECT 1 FROM episodes LIMIT 1").fetchone()):
            channels = _read(data)
    if db.execute("SELECT 1 FROM episodes WHERE file IS NOT NULL LIMIT 1").fetchone():
        values = recovery.read(db, "preferences")
        if "global_gib" not in values:
            recovery.write(db, "preferences", dict(values, storage_pending=True))
    _store(db, channels)
    return channels


def save(root, channels):
    with _writer(root) as db:
        before = recovery.snapshot(db, recovery.read(db, "channels") or [])
        _store(db, channels)
        recovery.archive(db, before, channels)


def settings(root, key, changes=None):
    """Read a settings group, optionally merging changes in the same transaction."""
    with _writer(root) as db:
        values = recovery.read(db, key)
        if changes is not None:
            channels = recovery.read(db, "channels") or []
            before = recovery.snapshot(db, channels)
            values.update(changes)
            recovery.write(db, key, values)
            recovery.archive(db, before, channels)
        return values


def backups(root):
    with _writer(root) as db:
        return recovery.list_backups(db)


def export(root, key=None):
    with _writer(root) as db:
        if key is not None:
            return recovery.previous(db, key)
        return recovery.snapshot(db, _load(db, root, Path("channels.toml")))
