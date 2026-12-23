"""Observe publication freshness independently of the scheduler loop."""
from contextlib import closing
import http.client
import os
import time

import application


def status(root):
    try:
        published = int((root / "current/lineup.json").stat().st_mtime)
    except FileNotFoundError:
        published = None
    state = application.status(root)["state"]
    if state == "failed":
        scheduler = "failed"
    elif published is not None:
        scheduler = "stalled" if time.time() - published > 7200 else "healthy"
    else:
        scheduler = "starting"
        if state == "pending" and time.time() - (root / ".application.json").stat().st_mtime > 7200:
            scheduler = "stalled"
    return dict(scheduler=scheduler, published=published, broadcaster=broadcaster())


def broadcaster():
    address = os.getenv("YOUTV_BROADCASTER")
    if not address:
        return "unconfigured"
    try:
        with closing(http.client.HTTPConnection(address, timeout=2)) as client:
            client.request("GET", "/health")
            with client.getresponse() as response:
                return {200: "healthy", 204: "idle"}.get(response.status, "offline")
    except (OSError, http.client.HTTPException):
        return "offline"
