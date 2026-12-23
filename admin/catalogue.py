"""Browse the shared Catalogue independently of Media pool membership."""
from contextlib import closing
import json
import sqlite3

import configuration
import library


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
        rows = db.execute("""SELECT e.video, title, creator, file, bytes, failure,
            json_group_array(source) AS urls FROM episodes e LEFT JOIN sources USING(video)
            GROUP BY e.video ORDER BY published DESC, e.video""")
        for row in rows:
            if needle and not any(needle in (row[key] or "").casefold() for key in ("title", "creator")):
                continue
            urls = json.loads(row["urls"])
            if selected:
                urls = [url for url in urls if url in selected["sources"]]
                if not urls:
                    continue
            if source and source not in urls:
                continue
            stored = library.intact_media(root, row)
            status = "stored" if stored else "failed" if row["failure"] else "indexed"
            excluded = exclusions.get(row["video"], [])
            if state == "excluded":
                if not excluded or (selected and None not in excluded and selected["number"] not in excluded):
                    continue
            elif state and state != status:
                continue
            if offset:
                offset -= 1
                continue
            results.append(dict(video=row["video"], title=row["title"], creator=row["creator"],
                                bytes=row["bytes"] if stored else 0, status=status, excluded=excluded,
                                failure=row["failure"]))
            if len(results) > library.PAGE:
                break
    return dict(episodes=results[:library.PAGE], more=len(results) > library.PAGE,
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
    airings = []
    for path in sorted(root.glob("[0-9]*/history.sqlite3")):
        if not path.parent.name.isdecimal():
            continue
        with closing(sqlite3.connect(path.absolute().as_uri() + "?mode=ro", uri=True)) as db:
            for start, finish in db.execute("SELECT start, finish FROM airings WHERE video=?", (video,)):
                airings.append(dict(channel=int(path.parent.name), start=start, finish=finish))
    return dict(airings=sorted(airings, key=lambda a: a["start"], reverse=True))
