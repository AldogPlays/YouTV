"""Advance a channel clock and preserve elapsed airings across restarts."""
from contextlib import closing
from datetime import datetime, timedelta
import json
import random
import sqlite3

DAY = timedelta(days=1)


def weight(published, now, boost):
    if not published:
        return 1
    age = max(0, now.timestamp() - published)
    return 1 + (boost - 1) * 0.5 ** (age / (7 * 86400))


def schedule(videos, previous, now, boost):
    # Keep already announced airings, including an in-progress episode.
    rows = []
    cursor = now
    last = None
    for row in previous:
        start, end = map(datetime.fromisoformat, (row["start"], row["finish"]))
        if end <= now:
            last = row["video"]
            continue
        contiguous = start == cursor if rows else start <= now
        if row["video"] not in videos or not contiguous:
            break
        if abs((end - start).total_seconds() * 1000 - videos[row["video"]]["duration"]) > 1000:
            break
        rows.append(row)
        cursor = end
    eligible = [v for v in videos if not videos[v].get("published_only")]
    active = [v for v in eligible if not videos[v].get("retiring")] or eligible
    while active and cursor < now + DAY:
        recent = [r["video"] for r in rows[-3:]] if rows else [last]
        options = [v for v in active if v not in recent]
        while not options and recent:
            recent.pop(0)
            options = [v for v in active if v not in recent]
        prior = videos.get(rows[-1]["video"] if rows else last, {}).get("creator")
        if prior:
            options = [v for v in options if videos[v].get("creator") != prior] or options
        weights = [weight(videos[v]["published"], cursor, boost) for v in options]
        video = random.choices(options, weights)[0]
        finish = cursor + timedelta(milliseconds=videos[video]["duration"])
        rows.append(dict(video=video, start=cursor.isoformat(), finish=finish.isoformat()))
        cursor = finish
    return rows


def remember(folder, rows, now):
    """Keep scheduled starts independently of the rolling guide."""
    folder.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(folder / "history.sqlite3")) as db, db:
        db.execute("""CREATE TABLE IF NOT EXISTS airings (
            start TEXT PRIMARY KEY, finish TEXT NOT NULL, video TEXT NOT NULL)""")
        db.executemany("INSERT OR IGNORE INTO airings VALUES (:start, :finish, :video)",
                       (row for row in rows if datetime.fromisoformat(row["start"]) <= now))


def previous(root, number):
    current = root / "current"
    state = (current if current.exists() else root) / str(number) / "schedule.json"
    return json.loads(state.read_text()) if state.exists() else []


def advance(root, channel, videos, now):
    number = channel["number"]
    old = previous(root, number)
    rows = schedule(videos, old, now, channel.get("freshness", 2))
    remember(root / str(number), old, now)
    return rows
