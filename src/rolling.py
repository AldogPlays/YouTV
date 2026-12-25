"""Plan a Channel's next downloads from the Catalogue before choosing local files."""
from collections import defaultdict
from datetime import UTC, datetime, timedelta
import json
import random

import eligibility
import timeline

WINDOW = 3


def candidates(db, channel, now, auto_retry):
    choices = {}
    clock = datetime.fromtimestamp(now, UTC)
    # Keep the draw stable across retries and identical Channel configurations.
    draw = random.Random(clock.date().toordinal())
    for source in channel["sources"]:
        rows = db.execute("""SELECT e.* FROM episodes e JOIN sources USING(video)
            WHERE source=? AND retry<=? AND (? OR failure IS NULL OR retry=0)
            AND video NOT IN (SELECT video FROM downloads WHERE state IN ('paused','cancelled'))
            ORDER BY published DESC, video""", (source, now, auto_retry))
        for row in rows:
            if row["video"] not in choices and eligibility.eligible(channel, source, row):
                key = row["video"]
                weight = timeline.weight(row["published"], clock, channel.get("freshness", 2))
                choices[key] = dict(row, group=row["creator"] or source, score=draw.random() ** (1 / weight),
                                    thumbnail=f"https://i.ytimg.com/vi/{key}/maxresdefault.jpg")
    return choices


def order(choices, previous):
    """Take turns by Creator, using the Source when upload metadata is sparse."""
    groups = defaultdict(list)
    selected = set(previous)
    for key, row in choices.items():
        if key not in selected:
            groups[row["group"]].append(key)
    recent = {choices[key]["group"]: i for i, key in enumerate(previous) if key in choices}
    for keys in groups.values():
        keys.sort(key=lambda k: (choices[k]["added"] or 0, -choices[k]["score"]), reverse=True)
    turn = len(previous)
    while groups:
        group = min(groups, key=lambda g: (recent.get(g, -1), choices[groups[g][-1]]["added"] or 0))
        yield groups[group].pop()
        recent[group] = turn
        turn += 1
        if not groups[group]:
            del groups[group]


class Plan:
    def __init__(self, root, number, choices, pool, now, explicit):
        self.choices = choices
        self.number = number
        old = timeline.previous(root, number)
        committed = [r["video"] for r in old if r["video"] in pool
                     and datetime.fromisoformat(r["finish"]).timestamp() > now]
        self.keep = set(committed)
        self.extended = len(set(choices) | set(pool)) > WINDOW
        forecast = root / "current" / str(number) / "guide.json"
        announced = []
        if forecast.exists():
            announced = [r["video"] for r in json.loads(forecast.read_text())
                         if r.get("planned") and r["video"] in choices and r["video"] not in self.keep]
        priority = [k for k in choices if k in explicit and k not in self.keep]
        self.upcoming = list(dict.fromkeys(priority + announced))
        self.upcoming.extend(order(choices, committed + self.upcoming))
        if not committed and pool and self.upcoming:
            # After downtime, restart immediately from disk and count that file
            # as the first slot, even when the entire old schedule has elapsed.
            cached = [k for k in self.upcoming if k in pool]
            if cached:
                group = choices[self.upcoming[0]]["group"]
                first = next((k for k in cached if choices[k]["group"] == group), cached[0])
                self.upcoming.remove(first)
                self.upcoming.insert(0, first)
                if len(self.upcoming) > WINDOW:
                    self.upcoming[1:] = order(choices, [first])
        slots = max(0, WINDOW - len(self.keep))
        self.keep.update(self.upcoming[:slots])
        self.work = [choices[k] for k in self.upcoming[:slots] if k not in pool]

    def advance(self, root, videos, clock, final, reserve=None):
        old = timeline.previous(root, self.number)
        timeline.remember(root / str(self.number), old, clock)
        rows, cursor, _ = timeline.continuing(videos, old, clock)
        confirmed = {r["video"] for r in rows}
        for key in self.upcoming:
            if key not in self.keep or key in confirmed or key not in videos or videos[key].get("published_only"):
                continue
            if len(confirmed) >= WINDOW:
                break
            finish = cursor + timedelta(milliseconds=videos[key]["duration"])
            rows.append(dict(video=key, start=cursor.isoformat(), finish=finish.isoformat()))
            cursor = finish
            confirmed.add(key)
        if reserve and cursor < clock + reserve:
            rows = timeline.schedule(videos, rows, clock, 1, reserve)
            confirmed.update(r["video"] for r in rows)
        if not rows or (len(rows) == 1 and (final or clock >= midpoint(rows[0]))):
            # A stalled transfer must not leave the broadcaster without a next file.
            rows = timeline.schedule(videos, rows, clock, 1, cursor - clock + timedelta(milliseconds=1))
            confirmed.update(r["video"] for r in rows)
        if not rows:
            return rows
        cursor = datetime.fromisoformat(rows[-1]["finish"])
        for key in self.upcoming:
            if cursor >= clock + timeline.DAY:
                break
            if key in confirmed or key not in self.choices:
                continue
            if (self.choices[key]["duration"] or 0) < 1000:
                break
            finish = cursor + timedelta(milliseconds=self.choices[key]["duration"])
            rows.append(dict(video=key, start=cursor.isoformat(), finish=finish.isoformat(), planned=True))
            cursor = finish
        return rows


def midpoint(row):
    start = datetime.fromisoformat(row["start"])
    return start + (datetime.fromisoformat(row["finish"]) - start) / 2


def wake_after(root, number, now):
    """Replenish as the current Episode ends, including short programmes."""
    try:
        rows = timeline.previous(root, number)
        if rows:
            return max(1, datetime.fromisoformat(rows[0]["finish"]).timestamp() - now)
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return 3600
