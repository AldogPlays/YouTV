"""Shared YouTube catalogue and bounded per-channel media pools."""
import json
import random
import re
import sqlite3
import subprocess
import tempfile
import time
from pathlib import Path
import downloads
import eligibility
import storage
import preferences
import rolling
import youtube_session

GIB = 1024**3
YTDLP = ["yt-dlp", "--ignore-config", "--js-runtimes", "node", "--no-progress",
         "--socket-timeout", "15", "--retries", "2", "--fragment-retries", "2"]
ID = re.compile(r"[\w-]{11}", re.ASCII)
PAGE = 50
SCAN_TIMEOUT = 120


def connect(root):
    root.mkdir(exist_ok=True, parents=True)
    db = sqlite3.connect(root / "catalogue.sqlite3", timeout=30)
    db.row_factory = sqlite3.Row
    db.executescript("""
        CREATE TABLE IF NOT EXISTS episodes (
            video TEXT PRIMARY KEY, title TEXT, creator TEXT, published INTEGER,
            duration INTEGER, description TEXT, file TEXT, bytes INTEGER,
            added INTEGER, failure TEXT, retry INTEGER DEFAULT 0);
        CREATE TABLE IF NOT EXISTS sources (
            source TEXT, video TEXT, PRIMARY KEY(source,video));
        CREATE TABLE IF NOT EXISTS scans (
            source TEXT PRIMARY KEY, cursor INTEGER, checked INTEGER);
        CREATE TABLE IF NOT EXISTS pool (
            channel INTEGER, video TEXT, PRIMARY KEY(channel,video));
    """)
    with db:
        db.execute("BEGIN IMMEDIATE")
        columns = {r["name"] for r in db.execute("PRAGMA table_info(episodes)")}
        if "kind" not in columns:
            db.execute("ALTER TABLE episodes ADD COLUMN kind TEXT DEFAULT 'videos'")
        if "restricted" not in columns:
            db.execute("ALTER TABLE episodes ADD COLUMN restricted INTEGER DEFAULT 0")
            db.execute("UPDATE episodes SET restricted=1 WHERE failure='age restricted'")
    db.executescript("""
        CREATE TABLE IF NOT EXISTS deletions (channel INTEGER PRIMARY KEY, release INTEGER, erase INTEGER);
        CREATE TABLE IF NOT EXISTS withdrawn (channel INTEGER, video TEXT, finish REAL,
            PRIMARY KEY(channel, video));
    """)
    downloads.initialize(db)
    return db


def scan(db, source, now, url, tab):
    # Always revisit the head. Overlap older pages to tolerate moving positions.
    last = db.execute("SELECT cursor FROM scans WHERE source=?", (url,)).fetchone()
    pos = last[0] if last else 1
    items = f"1:{PAGE}" if pos == 1 else f"1:10,{pos}:{pos + PAGE - 1}"
    result = subprocess.run(YTDLP + ["--flat-playlist", "--playlist-items", items,
        "--extractor-args", "youtubetab:approximate_date", "-J", "--", url],
        text=True, capture_output=True, check=True, timeout=SCAN_TIMEOUT)
    data = json.loads(result.stdout)
    if not isinstance(data, dict):
        raise ValueError("invalid Source response")
    entries = data.get("entries", [data])
    if not isinstance(entries, list) or not entries:
        raise ValueError("no entries returned")
    with db:
        for item in entries:
            if item is not None and not isinstance(item, dict):
                raise ValueError("invalid Episode metadata")
            if not item or not ID.fullmatch(item.get("id") or ""):
                continue
            video = item["id"]
            db.execute("""INSERT INTO episodes(video,title,creator,published,duration)
                VALUES(?,?,?,?,?) ON CONFLICT(video) DO UPDATE SET
                title=CASE WHEN excluded.title<>excluded.video THEN excluded.title ELSE episodes.title END,
                creator=coalesce(excluded.creator,episodes.creator),
                published=coalesce(nullif(excluded.published,0),episodes.published),
                duration=coalesce(nullif(excluded.duration,0),episodes.duration)
                WHERE episodes.added IS NULL""", (video, item.get("title") or video,
                item.get("channel") or data.get("channel"), eligibility.published(item),
                round(1000 * (item.get("duration") or 0))))
            if (item.get("age_limit") or 0) >= 18:
                db.execute("UPDATE episodes SET restricted=1 WHERE video=?", (video,))
            kind = eligibility.kind(item, tab)
            db.execute("""UPDATE episodes SET kind=? WHERE video=?
                          AND (kind IN ('videos', 'live') OR ? <> 'videos')""", (kind, video, kind))
            db.execute("INSERT OR IGNORE INTO sources VALUES(?,?)", (source, video))
        full = len(entries) >= PAGE + (10 if pos > 1 else 0)
        cursor = pos + PAGE - 5 if full else 1
        db.execute("INSERT OR REPLACE INTO scans VALUES(?,?,?)", (url, cursor, now))
    print(f"Indexed {source}: {len(entries)} entries, next offset {cursor}", flush=True)


def index(db, channels, now, force=False, *, failures=None, scan_hours=12, before_scan=None):
    scanned_sources = set()
    for source in dict.fromkeys(s for c in channels for s in c["sources"]):
        requested = db.execute("SELECT 1 FROM refresh_requests WHERE source=?", (source,)).fetchone()
        for url, tab in eligibility.tabs(source, channels):
            last = db.execute("SELECT checked FROM scans WHERE source=?", (url,)).fetchone()
            if not force and not requested and last and now - last[0] < scan_hours * 3600:
                continue
            if before_scan:
                before_scan()
            try:
                scan(db, source, now, url, tab)
                scanned_sources.add(source)
            except (subprocess.SubprocessError, OSError, ValueError, TypeError, OverflowError) as error:
                if failures is not None:
                    failures.add(source)
                print(f"Refresh failed for {url}: {error}. Keeping the catalogue.", flush=True)
        with db:
            db.execute("DELETE FROM refresh_requests WHERE source=?", (source,))
    return scanned_sources


def inspect_video(path):
    raw = subprocess.check_output(["ffprobe", "-v", "error", "-show_entries",
        "format=duration:stream=codec_type", "-of", "json", str(path)], timeout=30)
    probe = json.loads(raw)
    if not {"audio", "video"} <= {s["codec_type"] for s in probe["streams"]}:
        raise ValueError("incomplete media")
    duration = round(float(probe["format"]["duration"]) * 1000)
    if duration < 1000:
        raise ValueError("invalid duration")
    return duration


def store(db, root, path, info, channel, room, *, claimed=False):
    video = info["id"]
    if not ID.fullmatch(video) or path.stem != video:
        raise ValueError("unexpected video ID")
    size = path.stat().st_size
    if size > room:
        raise ValueError("cache limit")
    duration = inspect_video(path)
    if info.get("duration") and duration < info["duration"] * 1000 - 3000:
        raise ValueError("incomplete download")
    storage.check_promotion(db, root, size)
    target = root / "media" / path.name
    target.parent.mkdir(exist_ok=True)
    with db:
        db.execute("BEGIN IMMEDIATE")
        if claimed:
            downloads.check_active(db, video)
        known = db.execute("SELECT * FROM episodes WHERE video=?", (video,)).fetchone()
        known = dict(known) if known else {}
        restricted = (info.get("age_limit") or 0) >= 18 or bool(known.get("restricted"))
        kind = eligibility.kind(info, known.get("kind", "videos"))
        published = eligibility.published(info)
        title = info.get("title") or known.get("title") or video
        creator = info.get("channel") or known.get("creator")
        path.replace(target)
        db.execute("""INSERT OR REPLACE INTO episodes
          (video,title,creator,published,duration,description,file,bytes,added,kind,restricted)
          VALUES(?,?,?,?,?,?,?,?,?,?,?)""", (video, title, creator,
          published if published is not None else known.get("published"), duration, (info.get("description") or "")[:600],
          target.name, size, int(time.time()), kind, restricted))
        db.execute("INSERT OR IGNORE INTO pool VALUES(?,?)", (channel, video))
        downloads.transition(db, video, "completed", int(time.time()))


def fetch(db, root, channel, video, room, policy):
    slots = policy["concurrency"]
    height = policy["quality"]
    rate = int(policy["bandwidth_mib"] * 1024**2 / slots)
    throttle = ["--limit-rate", str(max(1, rate))] if policy["bandwidth_mib"] else []
    formats = (f"bv[height<={height}][height>={height * 5 // 6}][vcodec^=avc]+ba[acodec^=mp4a]/"
               f"bv*[height<={height}]+ba/b[height<={height}]")
    with (tempfile.TemporaryDirectory(dir=root, prefix=".youtv-transfer-") as scratch,
          youtube_session.download_options() as options):
        if not options:
            row = db.execute("SELECT restricted, failure FROM episodes WHERE video=?", (video,)).fetchone()
            if row["restricted"]:
                raise ValueError("age restricted")
            if row["failure"] == "sign-in required":
                raise ValueError("sign-in required")
        result = yield from downloads.transfer(db, video, Path(scratch), YTDLP + options + [
            "--progress", "--newline", "--progress-template",
            "download:youtv %(progress.downloaded_bytes)s %(progress.total_bytes)s "
            "%(progress.total_bytes_estimate)s %(progress.speed)s", "--no-playlist", "--abort-on-unavailable-fragments",
            *throttle, "--merge-output-format", "mkv",
            "--max-filesize", str(room), "--no-simulate", "--print-to-file",
            # Full info JSON can include cookies. Only stage fields used by store.
            "after_move:%(.{id,title,channel,timestamp,upload_date,description,duration,age_limit,live_status,was_live,webpage_url})j",
            scratch + "/%(id)s.info.json", "-f",
            formats, "-o", scratch + "/%(id)s.%(ext)s",
            "--", "https://www.youtube.com/watch?v=" + video], .25 / slots)
        if result.returncode:
            text = result.stderr.lower()
            reason = "age restricted" if "confirm your age" in text or "age-restricted" in text else (
                "sign-in required" if "sign in" in text or "login required" in text else "download failed")
            raise ValueError(reason)
        path = next((p for p in Path(scratch).glob(video + ".*")
                     if p.suffix in {".webm", ".mp4", ".mkv", ".mov"} and p.stem == video), None)
        if not path:
            raise ValueError("size limit or unavailable")
        info = json.loads(path.with_suffix(".info.json").read_text())
        if not options and (info.get("age_limit") or 0) >= 18:
            raise ValueError("age restricted")
        store(db, root, path, info, channel, room, claimed=True)


def members(db, channel):
    return db.execute("""SELECT e.* FROM episodes e JOIN pool p USING(video)
        WHERE p.channel=? AND e.file IS NOT NULL ORDER BY e.added, e.video""",
        (channel,)).fetchall()


def release(db, root, channel, row):
    # A channel gives up its own copy only. Other channels may still depend on it.
    with db:
        db.execute("DELETE FROM pool WHERE channel=? AND video=?", (channel, row["video"]))
        if not db.execute("SELECT 1 FROM pool WHERE video=?", (row["video"],)).fetchone():
            db.execute("UPDATE episodes SET file=NULL WHERE video=?", (row["video"],))
            (root / "media" / row["file"]).unlink(missing_ok=True)


def intact_media(root, row):
    if not row["file"]:
        return False
    path = root / "media" / row["file"]
    return path.is_file() and path.stat().st_size == row["bytes"]


def requested(db):
    return {row[0] for row in db.execute(
        "SELECT video FROM downloads WHERE state='pending' AND (priority OR retries > 0)")}


def select_work(db, channel, now, *, fill=True, auto_retry=True, deficit=0):
    number = channel["number"]
    current = members(db, number)
    choices = {}
    for source in channel["sources"]:
        rows = db.execute("""SELECT e.* FROM episodes e JOIN sources s USING(video)
            WHERE source=? AND retry<=? AND (? OR failure IS NULL OR retry=0)
            AND video NOT IN (SELECT video FROM downloads WHERE state IN ('paused','cancelled'))
            AND video NOT IN (SELECT video FROM pool WHERE channel=?)
            ORDER BY published DESC, video""", (source, now, auto_retry, number)).fetchall()
        rows = [r for r in rows if eligibility.eligible(channel, source, r)]
        if rows:
            choices[source] = rows
    waiting = {row[0] for row in db.execute(
        """SELECT video FROM downloads WHERE state IN ('pending', 'failed')
           AND ? IN (SELECT value FROM json_each(channels))""", (number,))}
    pending = {r["video"]: r for rows in choices.values() for r in rows if r["video"] in waiting}
    if deficit > 0:
        # Bound each cycle even when flat-playlist durations are missing.
        picks = {r["video"]: r for rows in choices.values() for r in rows}

        explicit = requested(db)

        def rank(row):
            return (row["video"] in explicit, row["video"] in waiting, not row["added"], row["published"] or 0)

        batch = []
        for row in sorted(picks.values(), key=rank, reverse=True):
            if (deficit <= 0 or len(batch) >= PAGE) and row["video"] not in explicit:
                break
            batch.append(row)
            deficit -= row["duration"] or 0
        return batch
    if not choices or not fill:
        return list(pending.values())
    # For a cold start, take one per source. Then add at most two per cycle.
    # Pick from the recent releases first, and draw an older video independently.
    if current:
        candidates = {r["video"]: r for rows in choices.values() for r in rows}
        ordered = sorted(candidates.values(), key=lambda r: r["published"] or 0, reverse=True)
        picks = ordered[:1]
        if len(ordered) > 1:
            picks.append(random.choice(ordered[max(1, len(ordered)//2):]))
    else:
        picks = list({rows[0]["video"]: rows[0] for rows in choices.values()}.values())
    pending.update((row["video"], row) for row in picks)
    return list(pending.values())


def recover_access(db, channels, now):
    # Reconsider only current assignments. Let normal planning handle sharing,
    # transfer limits and the final authorization check by YouTube.
    affected = set()
    for channel in channels:
        for source in channel["sources"]:
            rows = db.execute("""SELECT e.* FROM episodes e JOIN sources USING(video)
                WHERE source=? AND failure IN ('age restricted', 'sign-in required')
                AND video NOT IN (SELECT video FROM downloads WHERE state IN ('paused','cancelled'))""",
                (source,))
            affected.update(r["video"] for r in rows if eligibility.eligible(channel, source, r))
    # A zero delay permits this retry even with automatic retries disabled.
    # Keep the reason until fetch so a deferred job cannot run signed out.
    for video in affected:
        db.execute("UPDATE episodes SET retry=0 WHERE video=?", (video,))
        db.execute("""UPDATE downloads SET state='pending', updated=?, retries=retries+1
                      WHERE video=? AND state='failed'""", (now, video))


def unique_ms(pool):
    return sum(r["duration"] for r in pool.values() if not r.get("published_only"))


def population(db, root, channels):
    rows = []
    for channel in preferences.effective(root, channels):
        pool = playable(db, root, channel, repair=False)
        rows.append(dict(number=channel["number"], name=channel["name"],
                         playable=len(pool), unique_ms=unique_ms(pool)))
    return dict(target_hours=preferences.policy(root)["target_hours"], channels=rows)


def plan(db, root, channels, now, scanned_sources, pools, *, rotation=None):
    policy = preferences.policy(root)
    downloads.recover(db, root)
    # Keep a resume or retry from racing reconciliation of obsolete work.
    db.execute("BEGIN IMMEDIATE")
    generation = youtube_session.recovery()
    if generation:
        recover_access(db, channels, now)
    plans = {}
    keep = {}
    for channel in channels:
        number = channel["number"]
        if not policy["target_hours"]:
            choices = rolling.candidates(db, channel, now, policy["auto_retry"])
            pool = pools[number]
            selection = rolling.Plan(root, number, choices, pool, now, requested(db))
            keep[number] = selection.keep
            if rotation is not None and selection.extended:
                rotation[number] = selection
            plans[number] = selection.work
            continue
        fill = not members(db, number) or bool(scanned_sources.intersection(channel["sources"]))
        deficit = policy["target_hours"] * 3600000 - unique_ms(pools[number])
        plans[number] = select_work(db, channel, now, fill=fill,
                                    auto_retry=policy["auto_retry"], deficit=deficit)
    downloads.enqueue(db, {n: [r for r in rows if not intact_media(root, r)]
                           for n, rows in plans.items()}, int(now), reconcile=True)
    if keep and not preferences.load(root).get("storage_pending"):
        # An incoming owner has no pool row until refresh_all admits a local
        # share. Hold the old reference through that handoff.
        sharing = {r["video"] for rows in plans.values() for r in rows if intact_media(root, r)}
        for n, keys in keep.items():
            storage.trim(db, root, n, pools[n], keys | sharing, now)
    if generation:
        youtube_session.acknowledge(generation)
    return plans


def refresh(db, root, channel, protected, now, picks=None):
    number = channel["number"]
    if picks is None:
        picks = select_work(db, channel, now)
        downloads.enqueue(db, {number: [r for r in picks if not intact_media(root, r)]}, now)
    refresh_all(db, root, [channel], {number: protected}, now, {number: picks})


def attempt(db, root, number, key, maximum, policy, now):
    try:
        yield from fetch(db, root, number, key, maximum, policy)
    except storage.Deferred:
        downloads.transition(db, key, "pending", now)
    except downloads.Stopped:
        pass
    except (ValueError, OSError, subprocess.SubprocessError, KeyError, TypeError, OverflowError) as error:
        safe = {"age restricted", "sign-in required", "download failed", "unexpected video ID",
                "cache limit", "size limit or unavailable", "incomplete download",
                "incomplete media", "invalid duration"}
        reason = str(error) if str(error) in safe else "transfer or validation failed"
        print(f"Channel {number}: skipped {key}: {reason}", flush=True)
        delay = 30 * 86400 if reason == "age restricted" else 86400
        with db:
            db.execute("BEGIN IMMEDIATE")
            try:
                downloads.check_active(db, key)
            except downloads.Stopped:
                return
            if reason == "age restricted":
                db.execute("UPDATE episodes SET restricted=1 WHERE video=?", (key,))
            db.execute("UPDATE episodes SET retry=?, failure=? WHERE video=?",
                       (now + delay, reason, key))
            downloads.transition(db, key, "failed", now)


def refresh_all(db, root, channels, protected, now, work, progress=None, pools=None, check_state=None):
    """Share admission across Channels. Only yt-dlp processes run in parallel."""
    values = preferences.load(root)
    policy = preferences.policy(root)
    global_limit = int(values["global_gib"] * GIB)
    limits = {c["number"]: int(c.get("cache_gib", values["cache_gib"]) * GIB) for c in channels}
    by_number = {c["number"]: c for c in channels}
    owners = {}
    for number in limits:
        for row in work[number]:
            owners.setdefault(row["video"], []).append(number)
    target = policy["target_hours"] * 3600000
    filling = {n for n in limits if pools is not None and unique_ms(pools[n]) < target}
    # Give each empty Channel a first pick before extending another pool.
    order = sorted(limits, key=lambda n: (n not in filling, bool(pools and unique_ms(pools[n]))))
    remaining = {}
    for i in range(max((len(rows) for rows in work.values()), default=0)):
        for n in order:
            if i < len(work[n]):
                row = work[n][i]
                remaining[row["video"]] = row
    active = {}
    reservations = {}
    local_shares = {k for k, row in remaining.items() if intact_media(root, row)}

    def room(number, needed):
        pool = pools[number] if pools is not None else None
        return storage.make_room(db, root, number, protected[number] | local_shares, now, limits[number], needed,
                                 pool, filling=number in filling, pending=values.get("storage_pending"))

    def share(row):
        key = row["video"]
        for number in owners[key]:
            if db.execute("SELECT 1 FROM pool WHERE channel=? AND video=?", (number, key)).fetchone():
                continue
            reserved = sum(size for n, size in reservations.values() if n == number)
            if room(number, row["bytes"] + reserved):
                with db:
                    db.execute("INSERT OR IGNORE INTO pool VALUES(?,?)", (number, key))

    def updated(changed):
        if pools is not None:
            for n in changed:
                pools[n] = playable(db, root, by_number[n], protected[n])
        done = {n for n in changed if n in filling and unique_ms(pools[n]) >= target}
        if done:
            filling.difference_update(done)
            with db:
                db.execute("BEGIN IMMEDIATE")
                for key in remaining.keys() - requested(db):
                    if done.isdisjoint(owners[key]):
                        continue
                    owners[key] = [n for n in owners[key] if n not in done]
                    if owners[key]:
                        db.execute("UPDATE downloads SET channels=? WHERE video=? AND state='pending'",
                                   (json.dumps(owners[key]), key))
                    else:
                        del remaining[key]
                        db.execute("DELETE FROM downloads WHERE video=? AND state='pending'", (key,))
        if progress and (remaining or active):
            progress()

    try:
        while remaining or active:
            for selected in downloads.ordered(db, remaining.values()):
                if check_state:
                    check_state()
                if len(active) >= policy["concurrency"]:
                    break
                key = selected["video"]
                if key not in remaining:
                    continue
                row = db.execute("SELECT * FROM episodes WHERE video=? AND retry<=?", (key, now)).fetchone()
                if not row:
                    del remaining[key]
                    continue
                if intact_media(root, row):
                    del remaining[key]
                    share(row)
                    local_shares.discard(key)
                    updated(owners[key])
                    continue
                if (preferences.window_delay(policy, int(time.time()))
                        or (row["failure"] and row["retry"] and not policy["auto_retry"])):
                    del remaining[key]
                    continue
                for number in owners[key]:
                    limit = limits[number]
                    needed = storage.required(row, limit, global_limit)
                    if not room(number, needed):
                        continue
                    maximum, reason = storage.capacity(db, root, number, limit, row,
                                                       reservations=reservations.values())
                    if reason:
                        continue
                    if not downloads.transition(db, key, "active", now):
                        break
                    slots = min(policy["concurrency"] - len(active), len(remaining))
                    maximum = max(needed, maximum // slots)
                    reservations[key] = (number, maximum)
                    active[key] = attempt(db, root, number, key, maximum, policy, now)
                    break
                if key in active or not active:
                    del remaining[key]
            if not active:
                break
            changed = set()
            for key in wait_for_transfer(active, progress):
                changed.add(reservations[key][0])
                del active[key], reservations[key]
                if len(owners[key]) > 1:
                    row = db.execute("SELECT * FROM episodes WHERE video=?", (key,)).fetchone()
                    if intact_media(root, row):
                        share(row)
                        changed.update(owners[key])
            updated(changed)
    finally:
        for process in active.values():
            process.close()


def wait_for_transfer(active, progress):
    """Poll each process group until at least one reservation can be released."""
    while True:
        finished = [key for key, process in active.items() if not next(process, False)]
        if finished:
            return finished
        if progress:
            progress()


def playable(db, root, channel, protected=(), *, repair=True):
    result = {}
    allowed = {row["video"] for source in channel["sources"] for row in db.execute(
        """SELECT e.* FROM episodes e JOIN sources s USING(video) JOIN pool p USING(video)
           WHERE source=? AND channel=?""", (source, channel["number"]))
        if eligibility.eligible(channel, source, row)}
    for row in members(db, channel["number"]):
        if row["video"] not in allowed and row["video"] not in protected:
            continue
        if not intact_media(root, row):
            if not repair:
                continue
            with db:
                db.execute("DELETE FROM pool WHERE video=?", (row["video"],))
                db.execute("UPDATE episodes SET file=NULL WHERE video=?", (row["video"],))
            continue
        video = row["video"]
        path = root / "media" / row["file"]
        result[video] = dict(row, path=str(path.absolute()), published_only=video not in allowed,
                             url=f"https://www.youtube.com/watch?v={video}",
                             thumbnail=f"https://i.ytimg.com/vi/{video}/maxresdefault.jpg")
    storage.rotate(result, int(channel.get("cache_gib", 10) * GIB))
    return result


def status(db, channels):
    total, cached, size = db.execute(
        "SELECT count(*), count(file), sum(bytes) FILTER (WHERE file IS NOT NULL) FROM episodes"
    ).fetchone()
    print(f"Catalogue: {total} unique videos, {cached} on disk ({(size or 0)/GIB:.2f} GiB)")
    for channel in channels:
        rows = members(db, channel["number"])
        used = sum(r["bytes"] for r in rows) / GIB
        print(f'{channel["number"]} {channel["name"]}: {len(rows)} cached, '
              f'{used:.2f}/{channel.get("cache_gib", 10)} GiB')
        for source in channel["sources"]:
            count = db.execute("SELECT count(*) FROM sources WHERE source=?", (source,)).fetchone()[0]
            print(f"  {count:5} indexed  {source}")
    for row in db.execute("SELECT video, title, failure FROM episodes WHERE failure IS NOT NULL"):
        print(f'Skipped {row["video"]}: {row["failure"]} — {row["title"]}')
