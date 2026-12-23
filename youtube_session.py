"""An optional YouTube session, isolated from configuration and broadcaster data."""
from contextlib import contextmanager
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
from threading import Lock
import time


_lock = Lock()


def _path():
    return Path(os.getenv("YOUTV_PRIVATE", "private")) / "youtube.json"


def _read():
    try:
        return json.loads(_path().read_text())
    except FileNotFoundError:
        return {"state": "disconnected", "checked": None}


def status():
    record = _read()
    return {key: record[key] for key in ("state", "checked")}


@contextmanager
def _jar(cookies):
    # yt-dlp writes its jar back on exit. Give each process a private snapshot.
    with tempfile.NamedTemporaryFile(mode="w", dir=_path().parent) as jar:
        jar.write(cookies)
        jar.flush()
        yield ["--cookies", jar.name]


def _validate(cookies):
    # Watch Later is account-only. Never log playlist contents or diagnostics.
    with _jar(cookies) as options:
        try:
            result = subprocess.run(["yt-dlp", "--ignore-config", *options,
                "--flat-playlist", "--playlist-items", "1", "-J", "--",
                "https://www.youtube.com/playlist?list=WL"],
                capture_output=True, text=True, timeout=30)
            return not result.returncode and json.loads(result.stdout).get("id") == "WL"
        except (subprocess.SubprocessError, OSError, ValueError, AttributeError):
            raise ValueError("Could not check YouTube. Try again later.") from None


def change(body):
    with _lock:
        action = body.get("action")
        if action == "disconnect":
            _path().unlink(missing_ok=True)
            return status()
        if action == "upload":
            cookies = _parse(body.get("cookies"))
        elif action == "test":
            cookies = _read().get("cookies")
            if not cookies:
                raise ValueError("Upload cookies.txt before testing.")
        else:
            raise ValueError("Unknown YouTube action.")
        valid = _validate(cookies)
        if not valid and action == "upload":
            raise ValueError("YouTube could not verify this session. Check your cookies.txt file.")
        record = {"state": "connected" if valid else "expired",
                  "checked": int(time.time()), "cookies": cookies}
        with tempfile.NamedTemporaryFile(mode="w", dir=_path().parent, delete_on_close=False) as file:
            json.dump(record, file)
            file.close()
            os.replace(file.name, _path())
        return status()


def _parse(upload):
    error = "Upload a Netscape cookies.txt file exported for youtube.com only (256 KiB maximum)."
    if not isinstance(upload, str) or not upload.isascii() or len(upload) > 256 * 1024:
        raise ValueError(error)
    lines = upload.splitlines()
    if not lines or lines[0].strip() not in ("# Netscape HTTP Cookie File", "# HTTP Cookie File"):
        raise ValueError(error)
    rows = []
    for line in lines[1:]:
        if not line or line.startswith("#") and not line.startswith("#HttpOnly_"):
            continue
        row = line.removeprefix("#HttpOnly_")
        if not re.fullmatch(
                r"\.?([a-z0-9-]+\.)*youtube\.com\t(TRUE|FALSE)\t/[!-~]*\t(TRUE|FALSE)\t"
                r"[0-9]{1,12}\t[!-~]+\t[ -~]*", row):
            raise ValueError(error)
        rows.append(line)
    if not rows:
        raise ValueError(error)
    return "# Netscape HTTP Cookie File\n" + "\n".join(rows) + "\n"


@contextmanager
def download_options():
    record = _read()
    if record["state"] == "connected":
        with _jar(record["cookies"]) as options:
            yield options
    else:
        yield []
