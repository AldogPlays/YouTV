"""Refresh the shared catalogue and keep independently scheduled channels on air."""
import argparse
from contextlib import closing
from datetime import UTC, datetime
import os
from pathlib import Path
import time
import tomllib

import broadcast
import library
import timeline


def configure(path):
    channels = tomllib.loads(path.read_text())["channels"]
    if not channels or len({c["number"] for c in channels}) != len(channels):
        raise ValueError("Expected unique channel numbers")
    for c in channels:
        if type(c["number"]) is not int or c["number"] < 1 or not c["sources"]:
            raise ValueError("Expected positive channel number and at least one source")
        if not (1 <= c.get("freshness", 2) <= 10 and c.get("height", 1080) in (720, 1080)
                and 0 < c.get("cache_gib", 10) <= 10000):
            raise ValueError("Invalid channel preferences")
    return channels


def generate(root, channels, fetch=False, *, offline=False):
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


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--status", action="store_true", help="show catalogue, media and skipped videos")
    parser.add_argument("--fetch", action="store_true", help="refresh sources immediately")
    parser.add_argument("--watch", action="store_true", help="extend the guide every hour")
    args = parser.parse_args()
    channels = configure(Path("channels.toml"))
    if args.status:
        with closing(library.connect(Path("data"))) as db:
            library.status(db, channels)
        raise SystemExit()
    # Rebuild from the local pool first, even when an online refresh is due.
    if args.watch and Path("data/current").exists():
        try:
            generate(Path("data"), channels, offline=True)
            if ready := os.getenv("YOUTV_READY"):
                Path(ready).touch()
        except (RuntimeError, OSError) as exc:
            print(f"Offline restart unavailable: {exc}", flush=True)
    while True:
        try:
            generate(Path("data"), channels, args.fetch)
            if ready := os.getenv("YOUTV_READY"):
                Path(ready).touch()
        except (RuntimeError, OSError) as exc:
            if not args.watch:
                raise
            print(f"{exc} Retrying in five minutes.", flush=True)
            time.sleep(300)
            continue
        if not args.watch:
            break
        args.fetch = False
        time.sleep(3600)
