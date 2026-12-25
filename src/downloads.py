"""Persistent transfer activity. Only the scheduler claims jobs or admits media."""
import json
import math
import os
import signal
import shutil
import subprocess
import threading
import time


SCHEMA = """
    CREATE TABLE IF NOT EXISTS refresh_requests (source TEXT PRIMARY KEY);
    CREATE TABLE IF NOT EXISTS downloads (
        id INTEGER PRIMARY KEY, video TEXT NOT NULL, channels TEXT NOT NULL,
        state TEXT NOT NULL, updated INTEGER NOT NULL, progress REAL, speed REAL,
        retries INTEGER NOT NULL DEFAULT 0);
    CREATE UNIQUE INDEX IF NOT EXISTS outstanding ON downloads(video)
        WHERE state != 'completed';
"""


def initialize(db):
    db.executescript(SCHEMA)
    if not db.execute("SELECT 1 FROM pragma_table_info('downloads') WHERE name='priority'").fetchone():
        with db:
            db.execute("BEGIN IMMEDIATE")
            if not db.execute("SELECT 1 FROM pragma_table_info('downloads') WHERE name='priority'").fetchone():
                db.execute("ALTER TABLE downloads ADD COLUMN priority INTEGER NOT NULL DEFAULT 0")


wake = threading.Event()
ACTIONS = {"pause": (("active", "pending"), "paused"),
           "prioritize": (("pending", "paused"), None),
           "normal": (("pending", "paused"), None),
           "cancel": (("active", "pending", "paused", "failed"), "cancelled"),
           "retry": (("failed", "cancelled"), "pending"),
           "resume": (("paused",), "pending")}


def change(db, body, sources):
    action, job = body.get("action"), body.get("id")
    if action == "refresh":
        source = body.get("source")
        if not isinstance(source, str) or source not in sources:
            raise ValueError("Unknown or disabled Source.")
        with db:
            db.execute("INSERT OR IGNORE INTO refresh_requests VALUES(?)", (source,))
        wake.set()
        return
    if type(job) is not int or not 0 < job < 2**63 or not isinstance(action, str) or action not in ACTIONS:
        raise ValueError("Invalid download action.")
    allowed, state = ACTIONS[action]
    with db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT state, video FROM downloads WHERE id=?", (job,)).fetchone()
        if not row or row["state"] not in allowed:
            raise ValueError("Action unavailable for this download.")
        if state is None:
            db.execute("UPDATE downloads SET priority=? WHERE id=?", (action == "prioritize", job))
            return
        if action == "retry":
            db.execute("UPDATE episodes SET retry=0, failure=NULL WHERE video=?", (row["video"],))
        db.execute("""UPDATE downloads SET state=?, updated=?, progress=NULL, speed=NULL,
                      retries=retries+? WHERE id=?""", (state, int(time.time()), action == "retry", job))
    if state == "pending":
        wake.set()


def recover(db, root):
    # The scheduler lease excludes concurrent transfers during recovery.
    for directory in root.glob(".youtv-transfer-*"):
        if directory.is_dir() and not directory.is_symlink():
            shutil.rmtree(directory, ignore_errors=True)
    with db:
        db.execute("UPDATE downloads SET state='pending', progress=NULL, speed=NULL WHERE state='active'")


def enqueue(db, plans, now, *, reconcile=False):
    affected = {}
    for number, picks in plans.items():
        for row in picks:
            affected.setdefault(row["video"], []).append(number)
    with db:
        if reconcile:
            db.execute("""DELETE FROM downloads WHERE state='pending' AND video NOT IN
                (SELECT value FROM json_each(?))""", (json.dumps(list(affected)),))
        for video, numbers in affected.items():
            db.execute("""INSERT INTO downloads(video, channels, state, updated)
                VALUES(?, ?, 'pending', ?) ON CONFLICT(video) WHERE state != 'completed'
                DO UPDATE SET channels=excluded.channels""", (video, json.dumps(numbers), now))


def outstanding_channels(db):
    """Include interrupted transfers before the scheduler recovers them."""
    rows = db.execute("SELECT channels FROM downloads WHERE state IN ('pending', 'active')")
    return {number for row in rows for number in json.loads(row[0])}


def ordered(db, picks):
    # Re-read priority between transfers, including edits made during a long download.
    remaining = {row["video"]: row for row in picks}
    while remaining:
        high = {r[0] for r in db.execute(
            "SELECT video FROM downloads WHERE priority=1 AND state='pending'")}
        key = next((v for v in remaining if v in high), next(iter(remaining)))
        yield remaining.pop(key)


def transition(db, video, state, now):
    with db:
        return db.execute("""UPDATE downloads SET state=?, updated=?, progress=NULL, speed=NULL,
            retries=retries + (state='failed' AND ?='active')
            WHERE video=? AND state IN ('pending', 'failed', 'active')""", (state, now, state, video)).rowcount


def report(db, video, line):
    def number(token):
        try:
            value = float(token)
            return value if math.isfinite(value) and value >= 0 else None
        except ValueError:
            return None

    fields = line.split()
    if len(fields) != 5 or fields[0] != "youtv":
        return
    done, total, estimate, speed = map(number, fields[1:])
    size = total or estimate
    percent = min(100, round(100 * done / size, 1)) if done is not None and size else None
    with db:
        db.execute("UPDATE downloads SET progress=?, speed=? WHERE video=? AND state='active'",
                   (percent, speed, video))


class Stopped(Exception):
    """The operator interrupted this attempt."""


def check_active(db, video):
    if not db.execute("SELECT 1 FROM downloads WHERE video=? AND state='active'", (video,)).fetchone():
        raise Stopped


def transfer(db, video, directory, command, timeout):
    # Keep yt-dlp and its merger in one process group, isolated from the scheduler.
    log = directory / "progress"
    deadline = time.monotonic() + 3600
    with (log.open("w") as output, log.open(errors="replace") as events,
          subprocess.Popen(command, text=True, stdout=output, stderr=subprocess.PIPE,
                           start_new_session=True) as process):
        try:
            while True:
                try:
                    _, stderr = process.communicate(timeout=timeout)
                    break
                except subprocess.TimeoutExpired:
                    if time.monotonic() >= deadline:
                        raise
                    check_active(db, video)
                    lines = [line for line in events if line.startswith("youtv ")]
                    if lines:
                        report(db, video, lines[-1])
                    yield True  # Let the scheduler service the other process groups.
        except BaseException:
            if process.poll() is None:
                try:
                    os.killpg(process.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
            raise
        check_active(db, video)
        return subprocess.CompletedProcess(command, process.returncode, stderr=stderr)




def activity(db, sources=(), *, scan_hours=12, auto_retry=True):
    result = {"queue": [], "history": [], "failures": [], "sources": []}
    checked = dict(db.execute("SELECT source, checked FROM scans"))
    requested = {r[0] for r in db.execute("SELECT source FROM refresh_requests")}
    for source in sources:
        indexed = db.execute("SELECT count(*) FROM sources WHERE source=?", (source,)).fetchone()[0]
        last = checked.get(source)
        result["sources"].append(dict(source=source, indexed=indexed, last=last, requested=source in requested,
            next=last + scan_hours * 3600 if last is not None else None))
    for row in db.execute("""SELECT d.*, e.title, e.retry, e.failure FROM downloads d JOIN episodes e USING(video)
                              ORDER BY (d.state='pending' AND d.priority) DESC, d.updated DESC, d.id DESC"""):
        group = {"completed": "history", "cancelled": "history", "failed": "failures"}.get(row["state"], "queue")
        if group == "failures" and not auto_retry:
            row = dict(row, retry=None)
        result[group].append(dict(row, channels=json.loads(row["channels"]),
            actions=[key for key, (states, _) in ACTIONS.items() if row["state"] in states
                     and key != ("prioritize" if row["priority"] else "normal")]))
    return result
