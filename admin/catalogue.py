"""Browse the shared Catalogue independently of Media pool membership."""
from contextlib import closing
from datetime import datetime
import json
import time
import sqlite3

import configuration
import library
import timeline


def listing(root, query):
    if "video" in query:
        return history(root, query["video"][0])
    channels = configuration.load(root)
    needle = query.get("q", [""])[0].strip().casefold()
    number = query.get("channel", [""])[0]
    source = query.get("source", [""])[0]
    state = query.get("availability", [""])[0]
    selected = next((c for c in channels if str(c["number"]) == number), None)
    if number and not selected:
        raise ValueError("Select an existing Channel.")
    offset = max(0, int(query.get("offset", ["0"])[0]))
    exclusions = {}
    for video in configuration.settings(root, "exclusions").get("videos", []):
        exclusions[video] = [None]
    for channel in channels:
        for video in channel.get("excluded", []):
            exclusions.setdefault(video, []).append(channel["number"])
    results = []
    with closing(library.connect(root)) as db:
        sources = [r[0] for r in db.execute("SELECT DISTINCT source FROM sources ORDER BY source")]
        # A configuration restore can precede the first Source scan.
        rows = db.execute("""WITH videos AS (
                SELECT video FROM episodes UNION SELECT value AS video FROM json_each(?)
            ) SELECT v.video, e.title, creator, file, bytes, failure, e.video IS NULL AS missing,
                json_group_array(source) AS urls
            FROM videos v LEFT JOIN episodes e USING(video) LEFT JOIN sources USING(video)
            GROUP BY v.video ORDER BY published DESC, v.video""", (json.dumps(list(exclusions)),))
        for row in rows:
            if needle and not any(needle in (row[key] or "").casefold() for key in ("title", "creator")):
                continue
            excluded = exclusions.get(row["video"], [])
            urls = json.loads(row["urls"])
            if selected:
                urls = [url for url in urls if url in selected["sources"]]
                if not urls and selected["number"] not in excluded:
                    continue
            if source and source not in urls:
                continue
            stored = library.intact_media(root, row)
            status = "stored" if stored else "failed" if row["failure"] else "indexed"
            if row["missing"]:
                status = "unindexed"
            if state == "excluded":
                if not excluded or (selected and None not in excluded and selected["number"] not in excluded):
                    continue
            elif state and state != status:
                continue
            if offset:
                offset -= 1
                continue
            results.append(dict(video=row["video"], title=row["title"] or row["video"],
                                creator=row["creator"],
                                bytes=row["bytes"] if stored else 0, status=status, excluded=excluded,
                                failure=row["failure"]))
            if len(results) > library.PAGE:
                break
    return dict(page_size=library.PAGE, episodes=results[:library.PAGE], more=len(results) > library.PAGE,
                channels=[dict(number=c["number"], name=c["name"]) for c in channels], sources=sources)


def change(root, body):
    video, number = body.get("video"), body.get("channel")
    if (body.keys() != {"video", "channel", "excluded"} or type(body["excluded"]) is not bool
            or not isinstance(video, str) or not library.ID.fullmatch(video)):
        raise ValueError("Select an Episode and exclusion scope.")
    with configuration.edit(root, with_db=True) as (channels, db):
        if body["excluded"] and not db.execute("SELECT 1 FROM episodes WHERE video=?", (video,)).fetchone():
            raise ValueError("Unknown Episode.")
        if number is None:
            row = db.execute("SELECT value FROM configuration WHERE key='exclusions'").fetchone()
            values = json.loads(row[0]) if row else {}
            key = "videos"
        else:
            values = next((c for c in channels if c["number"] == number), None)
            if type(number) is not int or not values:
                raise ValueError("Select an existing Channel.")
            key = "excluded"
        videos = set(values.get(key, []))
        if body["excluded"]:
            videos.add(video)
        else:
            videos.discard(video)
        values[key] = sorted(videos)
        if number is None:
            db.execute("INSERT OR REPLACE INTO configuration VALUES ('exclusions', ?)",
                       (json.dumps(values),))


def history(root, video):
    now = time.time()
    airings = []
    for path in sorted(root.glob("[0-9]*/history.sqlite3")):
        if not path.parent.name.isdecimal():
            continue
        with closing(sqlite3.connect(path.absolute().as_uri() + "?mode=ro", uri=True)) as db:
            starts = dict(db.execute("SELECT start, finish FROM airings WHERE video=?", (video,)))
        # Started since the last scheduler pass, already on the published guide.
        number = int(path.parent.name)
        for row in timeline.previous(root, number):
            if row["video"] == video and datetime.fromisoformat(row["start"]).timestamp() <= now:
                starts[row["start"]] = row["finish"]
        airings.extend(dict(channel=number, start=start, finish=end) for start, end in starts.items())
    return dict(airings=sorted(airings, key=lambda a: a["start"], reverse=True))
