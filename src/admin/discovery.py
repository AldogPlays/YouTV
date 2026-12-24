"""Bounded, signed-out discovery. Only Source preview can issue an add token."""
import json
import subprocess
from urllib.parse import urlencode

import library
from . import sources

# ytsearch returns only videos. YoutubeSearchURLIE accepts YouTube's sp type
# filter, which is already percent-encoded before encoding the query string.
FILTERS = {"Creator": "EgIQAg%3D%3D", "Playlist": "EgIQAw%3D%3D"}


def destination(body, kind):
    if "browse" in body:
        url = sources.normalize(body["browse"])
        if kind == "Video":
            return url
        if kind == "Playlist" and url.endswith("/videos"):
            return url.removesuffix("/videos") + "/playlists"
        raise ValueError("Choose a Creator or playlist.")
    search = body.get("search")
    if kind not in ("Creator", "Playlist") or not isinstance(search, str) \
            or not 1 <= len(search.strip()) <= 200:
        raise ValueError("Enter a search of up to 200 characters.")
    return sources.BASE + "/results?" + urlencode(dict(search_query=search.strip(), sp=FILTERS[kind]))


def listing(body):
    kind = body.get("kind")
    url = destination(body, kind)
    try:
        result = subprocess.run(library.YTDLP + [
            "--flat-playlist", "--playlist-end", "12", "-J", "--", url],
            text=True, capture_output=True, check=True, timeout=30)
        data = json.loads(result.stdout)
        if not isinstance(data, dict) or not isinstance(data.get("entries"), list):
            raise ValueError
    except (ValueError, OSError, subprocess.SubprocessError):
        raise ValueError("YouTube discovery failed. Retry or paste a Creator or playlist URL.") from None
    items = []
    for entry in data["entries"]:
        if not isinstance(entry, dict) or not isinstance(entry.get("title"), str):
            continue
        if kind == "Video":
            video = entry.get("id")
            if isinstance(video, str) and library.ID.fullmatch(video):
                items.append(dict(name=entry["title"], type=kind, duration=entry.get("duration"),
                                  thumbnail=f"https://i.ytimg.com/vi/{video}/hqdefault.jpg"))
            continue
        try:
            target = sources.normalize(entry.get("url"))
        except ValueError:
            continue
        if target.endswith("/videos") != (kind == "Creator"):
            continue
        items.append(dict(name=entry["title"], type=kind, url=target,
                          thumbnail=sources.artwork(entry),
                          detail=entry.get("uploader_id" if kind == "Creator" else "channel")))
    return items
