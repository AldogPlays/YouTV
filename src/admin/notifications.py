"""Keep operational incident history in the private administrator volume."""
from contextlib import closing
from http.client import HTTPSConnection, HTTPException
import json
import os
from pathlib import Path
import re
import tempfile
from threading import Lock
import time

import configuration
import downloads
import library
import rolling
import storage
import youtube_session
from . import health

_lock = Lock()


def incidents(root):
    state = health.status(root)
    alerts = {}
    session = youtube_session.status()
    if session["state"] == "expired" and session.get("maintenance") == "stopped":
        alerts["youtube"] = "YouTube session expired. Replace cookies.txt in Settings → YouTube."
    if state["scheduler"] in ("failed", "stalled"):
        alerts["scheduler"] = f"Scheduler {state['scheduler']}. Check guide publication and the scheduler service."
    if state["broadcaster"] == "offline":
        alerts["broadcaster"] = "Broadcaster offline. Check the service and its network connection."
    channels = [c for c in configuration.load(root) if c.get("enabled", True)]
    with closing(library.connect(root)) as db:
        disk = storage.report(db, root, channels)
        pool = library.population(db, root, channels)
        failed = [job for job in downloads.activity(db)["failures"] if job["retries"]]
    if disk["free_bytes"] <= disk["reserve_bytes"]:
        alerts["disk"] = "Low disk space. Free space on the data volume to restore the reserve."
    target = pool["target_hours"]
    for channel in pool["channels"]:
        hours = channel["unique_ms"] / 3600000
        if not target and channel["playable"] < rolling.WINDOW:
            number = channel["number"]
            alerts[f"content-{number}"] = (
                f"Channel {number} has {channel['playable']} of {rolling.WINDOW} Episodes ready. Check Sources and Downloads.")
        elif hours < target:
            number = channel["number"]
            alerts[f"content-{number}"] = (
                f"Channel {number} has {hours:.1f} of {target} unique hours. Check Sources and Downloads.")
    if failed:
        affected = sorted({n for job in failed for n in job["channels"]})
        alerts["downloads"] = (f"{len(failed)} repeated download failures on Channels "
                               + ", ".join(map(str, affected)) + ". Review Downloads → Failures.")
    return alerts


def deliver(webhook, active, previous):
    lines = ["Alert · " + item["message"] for key, item in active.items() if key not in previous]
    lines.extend("Resolved · " + message for key, message in previous.items() if key not in active)
    if not lines:
        return True
    content = "YouTV\n" + "\n".join(lines)
    if len(content) > 1900:
        content = content[:1850] + "… See Dashboard for all notifications."
    try:
        with closing(HTTPSConnection("discord.com", timeout=4)) as client:
            client.request("POST", webhook, json.dumps({"content": content, "allowed_mentions": {"parse": []}}),
                           {"Content-Type": "application/json"})
            return 200 <= client.getresponse().status < 300
    except (OSError, HTTPException):
        # Neither exception messages nor response bodies are safe to expose.
        return False


def _path():
    return Path(os.getenv("YOUTV_PRIVATE", "private")) / "notifications.json"


def enabled():
    try:
        return bool(json.loads(_path().read_text()).get("webhook"))
    except (OSError, ValueError):
        return False


def check(root, body=None):
    path = _path()
    with _lock:
        state = json.loads(path.read_text()) if path.exists() else {}
        webhook = state.get("webhook")
        previous = state.get("sent", {})
        failed = state.get("delivery_failed", False)
        if body is not None:
            action = body.get("action")
            if action == "connect":
                url = body.get("webhook")
                if not isinstance(url, str) or not re.fullmatch(
                        r"https://discord\.com/api/webhooks/[0-9]{1,24}/[a-zA-Z0-9_-]{1,256}", url):
                    raise ValueError("Enter an HTTPS Discord webhook URL.")
                webhook, previous = url.removeprefix("https://discord.com"), {}
            elif action == "disconnect":
                webhook, previous, failed = None, {}, False
            elif action != "check":
                raise ValueError("Unknown notification action.")
        old = state.get("active", {})
        now = int(time.time())
        active = {key: dict(message=message, since=old.get(key, {}).get("since", now))
                  for key, message in incidents(root).items()}
        resolved = [dict(item, key=key, ended=now) for key, item in old.items() if key not in active]
        # A process-wide outage can only be noticed after the monitor resumes.
        checked = state.get("checked", now)
        if now - checked > 7200 and "scheduler" not in active and "scheduler" not in old:
            message = "Scheduler monitoring gap exceeded two hours. Check service uptime and guide coverage."
            resolved.insert(0, dict(key="gap", since=checked, ended=now, message=message))
            if webhook:
                previous["gap"] = message
        if webhook and body is not None:
            failed = not deliver(webhook, active, previous)
            if not failed:
                previous = {key: item["message"] for key, item in active.items()}
        result = dict(active=active, resolved=(resolved + state.get("resolved", []))[:50],
                      enabled=bool(webhook), delivery_failed=failed)
        record = dict(result, webhook=webhook, sent=previous, checked=now)
        if record != state:
            with tempfile.NamedTemporaryFile(dir=path.parent, delete=False, mode="w") as stream:
                json.dump(record, stream)
            Path(stream.name).replace(path)
        return result


def monitor(root):
    while True:
        try:
            check(root, {"action": "check"})
        except Exception:
            print("Notification check unavailable. Retrying in one minute.", flush=True)
        time.sleep(60)
