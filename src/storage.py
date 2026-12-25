"""Physical media and per-Channel accounting under the scheduler lease."""
from collections import Counter, defaultdict
from datetime import datetime
import shutil

import library
import preferences
import rolling
import timeline


def retained(db):
    return db.execute("SELECT * FROM episodes WHERE file IS NOT NULL ORDER BY added, video").fetchall()


def ownership(db):
    owners = defaultdict(set)
    for number, video in db.execute("SELECT channel, video FROM pool"):
        owners[video].add(number)
    return owners


def report(db, root, channels):
    values = preferences.load(root)
    owners = ownership(db)
    files = retained(db)
    physical = sum(r["bytes"] for r in files)
    used, exclusive = Counter(), Counter()
    saved = 0
    for row in files:
        refs = owners[row["video"]]
        saved += row["bytes"] * max(0, len(refs) - 1)
        for n in refs:
            used[n] += row["bytes"]
            if len(refs) == 1:
                exclusive[n] += row["bytes"]
    usage = []
    for channel in channels:
        number = channel["number"]
        usage.append(dict(number=number, name=channel["name"],
                          used_bytes=used[number], exclusive_bytes=exclusive[number],
                          budget_bytes=int(channel.get("cache_gib", values["cache_gib"]) * library.GIB)))
    free = shutil.disk_usage(root).free
    limit = int(values["global_gib"] * library.GIB)
    reserve = int(values["reserve_gib"] * library.GIB)
    shortage = max(physical - limit, reserve - free)
    paused = ""
    budgets = {c["number"]: c["budget_bytes"] for c in usage}
    for row in db.execute("""SELECT e.*, j.value AS channel FROM downloads d JOIN episodes e USING(video),
                             json_each(d.channels) j WHERE d.state='pending'"""):
        number = row["channel"]
        if number in budgets:
            budget = budgets[number]
            needed = required(row, budget, limit)
            if needed <= min(budget, limit):
                # Make headroom for one waiting job, never the whole queue.
                shortage = max(shortage, physical + needed - limit, reserve + 4 * needed - free)
            _, paused = headroom(number, needed, budget - used[number], limit - physical, free - reserve)
            if paused:
                break
    if physical >= limit:
        paused = "Global storage limit reached."
    if free <= reserve:
        paused = "Free-space reserve reached."
    cleanup = ""
    if ((physical and shortage > 0)
            or any(c["used_bytes"] > c["budget_bytes"] for c in usage)):
        cleanup = ("Cleanup pending. Retiring older files after published Airings finish. "
                   "Shared files and the last playable Episode stay until safe to release.")
    if cleanup and values.get("storage_pending"):
        cleanup = "Review and save storage settings before automatic cleanup can begin."
    return dict(paused=paused, cleanup=cleanup, physical_bytes=physical, saved_bytes=saved, free_bytes=free,
                limit_bytes=limit, reserve_bytes=reserve, channels=usage,
                reclaim_bytes=max(0, shortage))


def review(db, root, channels):
    values = preferences.load(root)
    fields = {k: values[k] for k in preferences.PRESETS["Conservative"]}
    usage = report(db, root, channels)
    return dict(usage, preferences=fields, presets=preferences.PRESETS,
                **preferences.volume(root, fields, usage["physical_bytes"]))


def required(row, limit, global_limit):
    # Before the first transfer flat playlist metadata rarely gives a size.
    estimate = min(library.GIB, max(1, min(limit, global_limit) // 4))
    return row["bytes"] or estimate


def capacity(db, root, number, limit, row, *, reservations=()):
    """Reserve the returned maximum before dispatching another worker."""
    values = preferences.load(root)
    global_limit = int(values["global_gib"] * library.GIB)
    reserve = int(values["reserve_gib"] * library.GIB)
    needed = required(row, limit, global_limit)
    used = sum(r["bytes"] for r in library.members(db, number))
    physical = sum(r["bytes"] for r in retained(db))
    free = shutil.disk_usage(root).free - reserve
    # --max-filesize applies separately to video and audio. At merge time
    # both inputs and their combined output may coexist on the volume.
    for channel, maximum in reservations:
        physical += maximum
        free -= 4 * maximum
        if channel == number:
            used += maximum
    return headroom(number, needed, limit - used, global_limit - physical, free)


def headroom(number, needed, channel_room, global_room, free):
    if free <= 0:
        return 0, "Free-space reserve reached."
    if global_room < needed:
        return 0, "Global storage limit leaves insufficient room."
    if free < 4 * needed:
        return 0, "Insufficient space to download and merge above the free-space reserve."
    if channel_room < needed:
        return 0, f"Channel {number} Cache budget leaves insufficient room."
    return min(channel_room, global_room, free // 4), ""


def published(root, number, now):
    return {r["video"] for r in timeline.previous(root, number)
            if datetime.fromisoformat(r["finish"]).timestamp() > now}


def rotate(pool, limit, retiring=()):
    """Count each Episode already leaving rotation once toward future headroom."""
    active = []
    for key, item in pool.items():
        item["retiring"] = key in retiring
        if not item["retiring"] and not item.get("published_only"):
            active.append(item)
    remaining = sum(item["bytes"] for item in active)
    for item in active[:-1]:
        if remaining < limit * 0.85:
            break
        item["retiring"] = True
        remaining -= item["bytes"]


def can_retire(video, playable):
    return video not in playable or len(playable) > 1


def trim(db, root, number, pool, keep, now):
    """Release surplus downloads, retaining a fallback until replacements arrive."""
    keep = keep | withdrawn(db, number, now)
    for row in library.members(db, number):
        key = row["video"]
        if key not in keep and (key not in pool or len(pool) > rolling.WINDOW):
            library.release(db, root, number, row)
            pool.pop(key, None)


def make_room(db, root, number, promised, now, limit, needed, pool, *, filling, pending):
    """A transfer may replace old media only after all promised Airings expire."""
    if needed > limit:
        return False
    current = library.members(db, number)
    room = limit - sum(r["bytes"] for r in current)
    if pending or room >= needed:
        return room >= needed
    keep = promised | withdrawn(db, number, now)
    if filling:
        keep.update(pool)
    playable = ({key for key, item in pool.items() if not item.get("published_only")}
                if pool is not None else {row["video"] for row in current})
    for row in current:
        key = row["video"]
        if key in keep or not can_retire(key, playable):
            continue
        library.release(db, root, number, row)
        playable.discard(key)
        if pool is not None:
            pool.pop(key, None)
        room += row["bytes"]
        if room >= needed:
            return True
    return False


def withdrawn(db, number, now):
    return {row[0] for row in db.execute(
        "SELECT video FROM withdrawn WHERE channel=? AND finish>?", (number, now))}


def cleanup(db, root, channels, now):
    """Retire oldest files first. Keep every outstanding publication intact."""
    if preferences.load(root).get("storage_pending"):
        return {}
    usage = report(db, root, channels)
    shortage = usage["reclaim_bytes"]
    excess = {c["number"]: c["used_bytes"] - c["budget_bytes"] for c in usage["channels"]}
    if shortage <= 0 and max(excess.values(), default=0) <= 0:
        return {}
    protected = {}
    remaining = {}
    for channel in channels:
        n = channel["number"]
        try:
            protected[n] = published(root, n, now) | withdrawn(db, n, now)
            remaining[n] = set(library.playable(db, root, channel))
        except (OSError, ValueError, TypeError, KeyError):
            # Unknown publication state must never authorize a release.
            continue
    owners = ownership(db)
    retiring = defaultdict(set)
    for row in retained(db):
        video = row["video"]
        refs = owners[video]
        # Don't strand a Channel by automatically evicting its last playable Episode.
        eligible = {n for n in refs if n in remaining and can_retire(video, remaining[n])}
        victims = {n for n in eligible if excess[n] > 0}
        if shortage > 0 and refs == eligible:
            victims = refs
        if victims and victims == refs:
            shortage -= row["bytes"]
        for n in victims:
            excess[n] -= row["bytes"]
            remaining[n].discard(video)
            if video in protected[n]:
                retiring[n].add(video)
            else:
                library.release(db, root, n, row)
    return retiring


class Deferred(Exception):
    """The host or administrator changed available space during a transfer."""


def check_promotion(db, root, size):
    # Scratch is on the media volume, so a rename needs no second copy.
    values = preferences.load(root)
    if (shutil.disk_usage(root).free < values["reserve_gib"] * library.GIB
            or sum(r["bytes"] for r in retained(db)) + size > values["global_gib"] * library.GIB):
        raise Deferred
