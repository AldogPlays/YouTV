"""Publish a complete generation of guide, channel definitions and playout."""
from datetime import datetime
import base64
import hashlib
import json
import http.client
from contextlib import closing
import os
import shutil
import uuid
import xml.etree.ElementTree as ET


def publish(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name("." + path.name + ".tmp")
    tmp.write_text(content, encoding="utf-8")
    tmp.replace(path)


def document(path, kind, version, **fields):
    uri = f"https://ersatztv.org/{kind}/version/{version}"
    publish(path, json.dumps(dict(version=uri, **fields), indent=2))


def guide_time(value):
    return datetime.fromisoformat(value).strftime("%Y%m%d%H%M%S +0000")


def channel_files(root, channel, videos, rows):
    number = str(channel["number"])
    folder = root / number
    tvg = f"youtv.{number}"
    state = folder / "schedule.json"
    guide = ET.Element("tv")
    items = []
    for row in rows:
        video = videos[row["video"]]
        start, stop = row["start"], row["finish"]
        if not row.get("planned"):
            items.append(dict(id=f"{number}-{start}", start=start, finish=stop,
                              source=dict(source_type="local", path=video["path"])))
        entry = ET.SubElement(guide, "programme", channel=tvg, start=guide_time(start),
                              stop=guide_time(stop))
        ET.SubElement(entry, "title").text = video["title"]
        if video.get("creator"):
            ET.SubElement(entry, "sub-title").text = video["creator"]
        if video.get("description"):
            ET.SubElement(entry, "desc").text = video["description"]
        if video.get("thumbnail"):
            ET.SubElement(entry, "icon", src=video["thumbnail"])
    publish(state, json.dumps([row for row in rows if not row.get("planned")]))
    if len(items) < len(rows):
        publish(folder / "guide.json", json.dumps(rows))
    # Next selects files by Unix time range. Atomically replace one rolling
    # file covering 1970–2100 so two overlapping files never compete.
    document(folder / "playout/0_4102444800.json", "playout", "0.0.8", items=items)
    publish(root / "xmltv" / f"{tvg}.xml", ET.tostring(guide, encoding="unicode"))
    width, height, bitrate = {720: (1280, 720, 4000), 1080: (1920, 1080, 7500)}[
        channel.get("height", 1080)]
    document(folder / "channel.json", "channel", "0.1.8",
             playout=dict(folder=str(root.parent.absolute() / "current" / number / "playout")), ffmpeg={},
             normalization=dict(audio=dict(mode="copy", copy_formats=["aac"], format="aac", channels=2),
                                video=dict(mode="copy", copy_formats=["h264"], format="h264", width=width,
                                           accel=os.getenv("YOUTV_ACCEL"), vaapi_device="/dev/dri/renderD128",
                                           height=height, bitrate_kbps=bitrate, buffer_kbps=2*bitrate)))
    entry = dict(number=number, name=channel["name"], group=channel.get("group") or "YouTV",
                 tvg_id=tvg, config=f"./{number}/channel.json")
    if channel.get("logo"):
        png = base64.b64decode(channel["logo"], validate=True)
        logo = "logos/" + hashlib.sha256(png).hexdigest() + ".png"
        (root / "logos").mkdir(exist_ok=True)
        (root / logo).write_bytes(png)
        entry["logo"] = "/" + logo
    return entry


def publish_lineup(root, plans, *, statuses=None):
    # Build into the inactive slot. Next reads through the same relative symlink
    # for both playout and XMLTV. No absolute host paths survive a migration.
    current = root / "current"
    slot = root / ("feed-b" if current.is_symlink() and current.readlink().name == "feed-a" else "feed-a")
    # A reused slot can still contain schedules and guides for removed Channels.
    if slot.exists():
        if current.exists() and slot.samefile(current):
            raise OSError("Refusing to clear the active lineup")
        shutil.rmtree(slot)
    (slot / "xmltv").mkdir(parents=True)
    lineup = [channel_files(slot, *plan) for plan in plans]
    document(slot / "lineup.json", "lineup", "0.0.1", channels=lineup,
             server=dict(bind_address=os.getenv("YOUTV_BIND", "0.0.0.0"), port=8409),
             output=dict(folder=os.getenv("YOUTV_HLS", "/tmp")), xmltv=dict(folder=str(root.absolute() / "current/xmltv")))
    for c in lineup:
        ET.parse(slot / "xmltv" / (c["tvg_id"] + ".xml"))
    address = os.getenv("YOUTV_BROADCASTER")
    if statuses is not None:
        publish(slot / "availability.json", json.dumps(statuses))
    link = root / ".next"
    link.unlink(missing_ok=True)
    link.symlink_to(slot.name, target_is_directory=True)
    if address:
        # The supervisor is read-only. Arm exactly this generation before
        # swapping the link, so a lost acknowledgement leaves the old feed live.
        generation = uuid.uuid4().hex
        publish(slot / "generation", generation)
        notify(address, "/prepare/" + slot.name)
        notify(address, "/commit/" + generation)
    link.replace(current)
    if address:
        # Wake the poller immediately. The symlink is the durable commit point.
        try:
            notify(address, "/activate")
        except OSError:
            pass


def notify(address, path):
    with closing(http.client.HTTPConnection(address, timeout=20)) as client:
        try:
            client.request("POST", path)
            if client.getresponse().status != 204:
                raise OSError("Broadcaster rejected the staged lineup")
        except http.client.HTTPException as exc:
            raise OSError("Broadcaster unavailable") from exc
