"""An optional YouTube session, isolated from configuration and broadcaster data."""
from contextlib import contextmanager, ExitStack
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
from threading import Lock
import time
import uuid

import downloads


_lock = Lock()
_INTERVAL = 6 * 3600


def _path():
    return Path(os.getenv("YOUTV_PRIVATE", "private")) / "youtube.json"


def _read():
    try:
        record = json.loads(_path().read_text())
        if (not isinstance(record, dict)
                or record.get("state") not in ("connected", "expired", "unavailable")
                or type(record.get("checked")) is not int
                or type(record.get("retry", 0)) is not int
                or not isinstance(record.get("recovery", ""), str)):
            raise ValueError
        record["cookies"] = _parse(record.get("cookies"))
        return record
    except (OSError, ValueError, RecursionError):
        return {"state": "disconnected", "checked": None}


def status():
    record = _read()
    result = {key: record[key] for key in ("state", "checked")}
    if record["state"] == "connected":
        result["maintenance"] = "active"
    elif record["state"] == "unavailable":
        result["maintenance"] = "retrying"
    elif record["state"] == "expired":
        result["maintenance"] = "stopped"
    return result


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
            if result.returncode:
                diagnostic = result.stderr.casefold()
                if any(text in diagnostic for text in (
                        "sign in", "login required", "cookies are no longer valid",
                        "playlist is private", "playlist does not exist")):
                    return None
                raise ValueError
            if json.loads(result.stdout).get("id") != "WL":
                raise ValueError
            return _parse(Path(options[1]).read_text(), refreshed=True)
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
        try:
            renewed = _validate(cookies)
        except ValueError:
            if action == "upload":
                raise
            record = _read()
            if record["state"] != "expired":
                _retry(record, int(time.time()))
            return status()
        if not renewed and action == "upload":
            raise ValueError("YouTube could not verify this session. Check your cookies.txt file.")
        _save(cookies, renewed, int(time.time()))
        if renewed:
            downloads.wake.set()
        return status()


def _save(cookies, renewed, now):
    record = {"state": "connected" if renewed else "expired",
              "checked": now, "cookies": renewed or cookies}
    if renewed:
        record["recovery"] = uuid.uuid4().hex
    _write(record)


def recovery():
    record = _read()
    if record["state"] == "connected":
        return record.get("recovery")


def acknowledge(generation):
    # Only consume the validation whose queue changes have committed.
    with _lock:
        record = _read()
        if record.get("recovery") == generation:
            del record["recovery"]
            try:
                _write(record)
            except OSError:
                print("Could not acknowledge YouTube validation. Check private storage.", flush=True)


def _retry(record, now):
    _write(dict(record, state="unavailable", retry=now + 3600))


def _write(record):
    file = tempfile.NamedTemporaryFile(mode="w", dir=_path().parent, delete=False)
    try:
        with file:
            json.dump(record, file)
        os.replace(file.name, _path())
    finally:
        Path(file.name).unlink(missing_ok=True)


def maintain(now):
    # Private storage can fail independently of the media volume.
    try:
        _maintain(now)
    except OSError:
        print("YouTube session maintenance unavailable. Check private storage.", flush=True)


def _maintain(now):
    record = _read()
    if record["state"] not in ("connected", "unavailable"):
        return
    if now < record.get("retry", record["checked"] + _INTERVAL):
        return
    try:
        renewed = _validate(record["cookies"])
    except ValueError:
        with _lock:
            if record == _read():
                _retry(record, now)
        return
    with _lock:
        if record == _read():
            _save(record["cookies"], renewed, now)


def _parse(upload, *, refreshed=False):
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
        # yt-dlp may receive cookies for other domains during validation.
        if refreshed and not re.match(r"\.?([a-z0-9-]+\.)*youtube\.com\t", row):
            continue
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
    with ExitStack() as stack:
        options = []
        if record["state"] == "connected":
            try:
                options = stack.enter_context(_jar(record["cookies"]))
            except OSError:
                pass
        yield options
