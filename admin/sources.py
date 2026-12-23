"""Public YouTube metadata and Channel Source assignments."""
import json
import re
import secrets
import threading
import time
import subprocess
from urllib.parse import parse_qs, unquote, urlsplit

import configuration
import library

BASE = "https://www.youtube.com"
INVALID = "Enter a YouTube Creator or playlist URL, without an individual video."


def normalize(value):
    if not isinstance(value, str) or len(value) > 2048:
        raise ValueError(INVALID)
    parts = urlsplit(value.strip())
    if parts.scheme not in ("http", "https") or parts.netloc.lower() not in (
            "youtube.com", "www.youtube.com", "m.youtube.com"):
        raise ValueError(INVALID)
    path = unquote(parts.path).rstrip("/")
    if re.fullmatch(r"/(?:@[\w.-]+|(?:channel|user|c)/[\w.-]+)(?:/videos)?", path):
        if any(segment in (".", "..") for segment in path.split("/")):
            raise ValueError(INVALID)
        return BASE + path.removesuffix("/videos") + "/videos"
    lists = parse_qs(parts.query).get("list", [])
    if path == "/playlist" and len(lists) == 1 and re.fullmatch(r"[\w-]+", lists[0], re.ASCII):
        return BASE + "/playlist?list=" + lists[0]
    raise ValueError(INVALID)


def artwork(data):
    thumbnails = data.get("thumbnails")
    if isinstance(thumbnails, list):
        for item in reversed(thumbnails):
            url = item.get("url") if isinstance(item, dict) else None
            if isinstance(url, str) and re.fullmatch(
                    r"https://(?:i\.ytimg\.com|yt3\.(?:ggpht|googleusercontent)\.com)/\S+", url):
                return url
    return None


def resolve(url):
    try:
        result = subprocess.run(library.YTDLP + [
            "--flat-playlist", "--playlist-items", "1", "-J", "--", url],
            text=True, capture_output=True, check=True, timeout=30)
        data = json.loads(result.stdout)
        if not isinstance(data, dict) or data.get("_type") != "playlist":
            raise ValueError
        creator = url.endswith("/videos")
        if creator:
            identity = data.get("channel_id") or data.get("id")
            if not re.fullmatch(r"UC[\w-]{22}", identity, re.ASCII):
                raise ValueError
            url = BASE + "/channel/" + identity + "/videos"
        name = data.get("channel" if creator else "title")
        if not isinstance(name, str) or not name.strip():
            raise ValueError
        thumbnail = artwork(data)
        entries = data.get("entries") or []
        if not thumbnail and isinstance(entries, list) and entries and isinstance(entries[0], dict):
            video = entries[0].get("id")
            if isinstance(video, str) and library.ID.fullmatch(video):
                thumbnail = f"https://i.ytimg.com/vi/{video}/hqdefault.jpg"
        return dict(type="Creator" if creator else "Playlist", url=url,
                    name=name, thumbnail=thumbnail)
    except (ValueError, TypeError, OSError, subprocess.SubprocessError):
        raise ValueError("Cannot preview this Source. Check the URL or try again later.") from None


# Only resolved URLs can be confirmed. Keep network I/O outside the lineup transaction.
_previews = {}
_lock = threading.Lock()


def change(root, body):
    action = body.get("action")
    number = body.get("number")
    if type(number) is not int or number <= 0:
        raise ValueError("Choose a Channel.")
    if action == "preview":
        requested = normalize(body.get("url"))
        preview = resolve(requested)
        token = secrets.token_urlsafe()
        with _lock:
            if len(_previews) >= 100:
                del _previews[next(iter(_previews))]
            _previews[token] = (root, time.monotonic() + 600, requested, preview["url"])
        return dict(preview, token=token)
    if action not in ("add", "remove", "age", "filters"):
        raise ValueError("Invalid Source action.")
    token = body.get("token")
    with _lock:
        entry = _previews.get(token) if isinstance(token, str) else None
    if action == "add" and (not entry or entry[0] != root or entry[1] < time.monotonic()):
        raise ValueError("Preview the Source again before adding it.")
    with configuration.edit(root) as channels:
        channel = next((c for c in channels if c["number"] == number), None)
        if channel is None:
            raise ValueError("Channel no longer exists.")
        sources = channel["sources"]
        if action == "age":
            channel["allow_restricted"] = body.get("allow_restricted")
            return {"saved": True}
        if action in ("remove", "filters"):
            url = body.get("url")
            if url not in sources:
                raise ValueError("Source no longer assigned.")
            if action == "filters":
                channel.setdefault("filters", {})[url] = body.get("filters")
                return {"saved": True}
            sources.remove(url)
            channel.get("filters", {}).pop(url, None)
            return {"saved": True}
        if any(normalize(url) in entry[2:] for url in sources):
            raise ValueError("This Source is already assigned to this Channel.")
        sources.append(entry[3])
    return {"saved": True}
