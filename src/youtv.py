"""Refresh the shared catalogue and keep independently scheduled channels on air."""
import argparse
from contextlib import closing, contextmanager
from datetime import UTC, datetime, timedelta
import fcntl
import os
import sqlite3
from pathlib import Path
import time
import xml.etree.ElementTree as ET

import application
import availability
import broadcast
import configuration
import deletion
import downloads
import preferences
import library
import rolling
import timeline
import storage
import youtube_session


def generate(root, channels, fetch=False, *, offline=False):
    while True:
        state = configuration.snapshot(root)
        if channels is None:
            channels = configuration.load(root)
        channels = preferences.effective(root, channels)
        try:
            with application.applying(root, channels) as applied:
                return _generate(root, channels, fetch, offline=offline, state=state, applied=applied)
        except Replan:
            channels = None
            fetch = False


class Replan(Exception):
    """A saved edit superseded the current admission and publication plan."""


def _generate(root, channels, fetch, *, offline, state, applied):
    channels = [channel for channel in channels if channel.get("enabled", True)]
    with closing(library.connect(root)) as db:
        policy = preferences.policy(root)
        failures = set()
        scanned_sources = set()

        def cover_scan():
            reserve = timedelta(seconds=library.SCAN_TIMEOUT + 10)
            for c in channels:
                try:
                    rows = timeline.previous(root, c["number"])
                    if not rows:
                        continue
                    remaining = datetime.fromisoformat(rows[-1]["finish"]).timestamp() - time.time()
                    if not 0 < remaining <= reserve.total_seconds():
                        continue
                except (ValueError, KeyError, TypeError, OSError):
                    continue
                # Use the same cached publication path as a restart. This also
                # protects any new fallback Airings before the next admission.
                _cycle(db, root, channels, state, applied, failures, set(), offline=True, reserve=reserve)
                break

        now = int(time.time())
        if not offline:
            youtube_session.maintain(now)
            scanned_sources = library.index(db, channels, now, fetch, failures=failures,
                scan_hours=policy["scan_hours"], before_scan=cover_scan if not policy["target_hours"] else None)
        return _cycle(db, root, channels, state, applied, failures, scanned_sources, offline=offline)


def _cycle(db, root, channels, state, applied, failures, scanned_sources, *, offline, reserve=None):
    def check_state():
        if configuration.scheduling_state(db) != state:
            raise Replan

    check_state()
    # Airings can end between whole seconds, including while Sources are scanning.
    now = time.time()
    retiring = storage.cleanup(db, root, channels, now)
    statuses = {}
    pools = {}
    protected = {}
    for channel in channels:
        n = channel["number"]
        try:
            published = storage.published(root, n, now)
            pools[n] = library.playable(db, root, channel, published)
            protected[n] = published
        except (ValueError, KeyError, TypeError, OSError):
            statuses[n] = availability.describe(channel, error="Cannot read schedule or media.")

    publication = timeline.Publication(pools, now)
    rotation = {}

    def publish(*, final=False):
        outstanding = downloads.outstanding_channels(db)
        plans = []
        clock = datetime.fromtimestamp(time.time(), UTC)
        for channel in channels:
            n = channel["number"]
            if n not in pools:
                continue
            videos = pools[n]
            if n in retiring:
                storage.rotate(videos, int(channel["cache_gib"] * library.GIB), retiring[n])
            statuses[n] = availability.describe(
                channel, len(videos), refresh_failed=bool(failures.intersection(channel["sources"])))
            if not videos:
                continue
            try:
                horizon = publication.horizon(n, videos, outstanding, final)
                if n in rotation:
                    selection = rotation[n]
                    rows = selection.advance(root, videos, clock, final, reserve)
                    if rows and not final:
                        last = next(r for r in reversed(rows) if not r.get("planned"))
                        publication.due = min(publication.due, rolling.midpoint(last).timestamp())
                    videos = selection.choices | videos
                else:
                    rows = timeline.advance(root, channel, videos, clock, horizon)
            except (ValueError, KeyError, TypeError, OSError, sqlite3.Error):
                statuses[n] = availability.describe(channel, error="Cannot advance schedule or history.")
                continue
            plans.append((channel, videos, rows))
            print(f'{channel["name"]}: {len(pools[n])} videos ready', flush=True)
        if offline and not plans and any((root / "current" / str(c["number"])).exists() for c in channels):
            raise RuntimeError("No playable media. Retaining previous guide.")
        check_state()
        withdrawn = deletion.withdraw(db, root, {c["number"] for c in channels}, clock)
        broadcast.publish_lineup(root, plans, statuses=statuses)
        applied()
        deletion.cleanup(db, root, withdrawn)
        for channel, _, rows in plans:
            timeline.remember(root / str(channel["number"]), rows[:1], clock)
            protected[channel["number"]] = {row["video"] for row in rows if not row.get("planned")}
        if ready_file := os.getenv("YOUTV_READY"):
            Path(ready_file).touch()

    if not offline:
        ready = [c for c in channels if c["number"] in pools]
        work = library.plan(db, root, ready, now, scanned_sources, pools, rotation=rotation)
        # A batch of local shares can finish before we extend the guide.
        if any(pools.values()) and any(not library.intact_media(root, row)
                                       for picks in work.values() for row in picks):
            publish()

        def progress():
            if publication.ready(pools, time.time()):
                publish()

        library.refresh_all(db, root, ready, protected, int(now), work, progress, pools, check_state)
        trim = rotation and not preferences.load(root).get("storage_pending")
        for channel in ready:
            n = channel["number"]
            if work[n]:
                pools[n] = library.playable(db, root, channel, protected[n])
                if n in rotation:
                    if trim:
                        storage.trim(db, root, n, pools[n], rotation[n].keep | protected[n], now)
                    for row in work[n]:
                        if row["video"] not in pools[n]:
                            rotation[n].choices.pop(row["video"], None)
    elif not (policy := preferences.policy(root))["target_hours"]:
        for channel in channels:
            n = channel["number"]
            if n in pools:
                choices = rolling.candidates(db, channel, now, policy["auto_retry"])
                plan = rolling.Plan(root, n, choices, pools[n], now, set())
                if plan.extended:
                    rotation[n] = plan
    publish(final=True)
    return statuses


@contextmanager
def scheduler_lock(root):
    """Hold one scheduler lease for the entire watch or manual refresh."""
    root.mkdir(parents=True, exist_ok=True)
    with (root / ".scheduler.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise SystemExit("A scheduler is already running on this dataset") from None
        yield


def run(root, args):
    if args.watch and os.getenv("YOUTV_ADMIN"):
        import admin
        admin.start(root)
        from admin import notifications
        from threading import Thread
        Thread(target=notifications.monitor, args=(root,), daemon=True).start()
    restart = args.watch and (root / "current").exists()
    while True:
        channels = None
        delay = 3600
        try:
            channels = preferences.effective(root, configuration.load(root))
            if not channels and not args.watch and not (root / "current").exists():
                break
            if restart:
                restart = False
                try:
                    generate(root, None, offline=True)
                except (RuntimeError, OSError) as exc:
                    print(f"Offline restart unavailable: {exc}", flush=True)
            generate(root, None, args.fetch)
            args.fetch = False
            policy = preferences.policy(root)
            now = time.time()
            delay = min(delay, preferences.window_delay(policy, int(now)) or delay)
            if not policy["target_hours"]:
                for channel in channels:
                    if channel.get("enabled", True):
                        delay = min(delay, rolling.wake_after(root, channel["number"], now))
        except (RuntimeError, OSError, ValueError, sqlite3.Error, ET.ParseError) as exc:
            if not args.watch:
                raise SystemExit(str(exc))
            delay = 30
            print(f"{exc} Retrying in {delay} seconds.", flush=True)
        if not args.watch:
            break
        deadline = time.monotonic() + delay
        while time.monotonic() < deadline:
            if downloads.wake.wait(min(2, max(0, deadline - time.monotonic()))):
                downloads.wake.clear()
                break
            try:
                if preferences.effective(root, configuration.load(root)) != channels:
                    break
            except (ValueError, sqlite3.Error, OSError):
                continue


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--status", action="store_true", help="show catalogue, media and skipped videos")
    parser.add_argument("--fetch", action="store_true", help="refresh sources immediately")
    parser.add_argument("--watch", action="store_true", help="extend the guide every hour")
    args = parser.parse_args()
    root = Path("data")
    if args.status:
        try:
            channels = preferences.effective(root, configuration.load(root))
        except ValueError as exc:
            raise SystemExit(str(exc))
        with closing(library.connect(root)) as db:
            library.status(db, channels)
    else:
        with scheduler_lock(root):
            run(root, args)
