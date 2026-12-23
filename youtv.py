"""Refresh the shared catalogue and keep independently scheduled channels on air."""
import argparse
from contextlib import closing, contextmanager
from datetime import UTC, datetime
import fcntl
import os
from pathlib import Path
import time

import application
import broadcast
import configuration
import library
import timeline


def generate(root, channels, fetch=False, *, offline=False):
    with application.applying(root, channels):
        return _generate(root, channels, fetch, offline=offline)


def _generate(root, channels, fetch, *, offline):
    with closing(library.connect(root)) as db:
        now = int(time.time())
        scanned_sources = set() if offline else library.index(db, channels, now, fetch)
        pools = {}
        for channel in channels:
            n = channel["number"]
            protected = {r["video"] for r in timeline.previous(root, n)
                         if datetime.fromisoformat(r["finish"]).timestamp() > now}
            pools[n] = library.prepare_pool(db, root, channel, protected, now,
                                            scanned_sources, offline=offline)
        plans = []
        clock = datetime.now(UTC)
        for channel in channels:
            videos = pools[channel["number"]]
            if not videos:
                raise RuntimeError(f'No playable media for {channel["name"]}. Retaining previous guide.')
            plans.append((channel, videos, timeline.advance(root, channel, videos, clock)))
            print(f'{channel["name"]}: {len(videos)} videos ready', flush=True)
        broadcast.publish_lineup(root, plans)
        for channel, _, rows in plans:
            timeline.remember(root / str(channel["number"]), rows[:1], clock)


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
    restart = args.watch and (root / "current").exists()
    while True:
        try:
            channels = configuration.load(root)
            if not channels:
                if not args.watch:
                    break
                time.sleep(5)
                continue
            if restart:
                restart = False
                try:
                    generate(root, channels, offline=True)
                    if ready := os.getenv("YOUTV_READY"):
                        Path(ready).touch()
                except (RuntimeError, OSError) as exc:
                    print(f"Offline restart unavailable: {exc}", flush=True)
            generate(root, channels, args.fetch)
            if ready := os.getenv("YOUTV_READY"):
                Path(ready).touch()
        except (RuntimeError, OSError, ValueError) as exc:
            if not args.watch:
                raise SystemExit(str(exc))
            print(f"{exc} Retrying in five minutes.", flush=True)
            time.sleep(300)
            continue
        if not args.watch:
            break
        args.fetch = False
        time.sleep(3600)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--status", action="store_true", help="show catalogue, media and skipped videos")
    parser.add_argument("--fetch", action="store_true", help="refresh sources immediately")
    parser.add_argument("--watch", action="store_true", help="extend the guide every hour")
    args = parser.parse_args()
    root = Path("data")
    if args.status:
        try:
            channels = configuration.load(root)
        except ValueError as exc:
            raise SystemExit(str(exc))
        with closing(library.connect(root)) as db:
            library.status(db, channels)
    else:
        with scheduler_lock(root):
            run(root, args)
