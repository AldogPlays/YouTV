"""Persistent transfer activity. Only the scheduler claims jobs or admits media."""
from concurrent.futures import ThreadPoolExecutor, wait
import json
import math
import shutil
import subprocess


SCHEMA = """
    CREATE TABLE IF NOT EXISTS downloads (
        id INTEGER PRIMARY KEY, video TEXT NOT NULL, channels TEXT NOT NULL,
        state TEXT NOT NULL, updated INTEGER NOT NULL, progress REAL, speed REAL,
        retries INTEGER NOT NULL DEFAULT 0);
    CREATE UNIQUE INDEX IF NOT EXISTS outstanding ON downloads(video)
        WHERE state != 'completed';
"""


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


def transition(db, video, state, now):
    with db:
        db.execute("""UPDATE downloads SET state=?, updated=?, progress=NULL, speed=NULL,
            retries=retries + (state='failed' AND ?='active')
            WHERE video=? AND state != 'completed'""", (state, now, state, video))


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


def transfer(db, video, directory, command):
    # Read an independent descriptor so polling never moves the downloader's offset.
    log = directory / "progress"
    with log.open("w") as output, log.open(errors="replace") as events, ThreadPoolExecutor(1) as pool:
        future = pool.submit(subprocess.run, command, text=True, stdout=output,
                             stderr=subprocess.PIPE, timeout=3600)
        while not wait([future], timeout=.25).done:
            lines = [line for line in events if line.startswith("youtv ")]
            if lines:
                report(db, video, lines[-1])
        return future.result()


def activity(db):
    result = {"queue": [], "history": [], "failures": []}
    for row in db.execute("""SELECT d.*, e.title, e.retry, e.failure FROM downloads d JOIN episodes e USING(video)
                              ORDER BY d.updated DESC, d.id DESC"""):
        group = {"completed": "history", "failed": "failures"}.get(row["state"], "queue")
        result[group].append(dict(row, channels=json.loads(row["channels"])))
    return result
