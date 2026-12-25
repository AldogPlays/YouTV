"""Read the same published generation as the household broadcaster."""
from datetime import datetime
import json
import time
from urllib.parse import quote
import xml.etree.ElementTree as ET


def listing(root):
    now = time.time()
    # Pin the slot before reading separate files. A pending configuration
    # change must never relabel an already published Airing.
    feed = (root / "current").resolve()
    try:
        lineup = json.loads((feed / "lineup.json").read_text())
    except FileNotFoundError:
        return dict(now=now, channels=[])
    channels = []
    for channel in lineup["channels"]:
        number, identity = channel["number"], channel["tvg_id"]
        forecast = feed / number / "guide.json"
        schedule = json.loads((forecast if forecast.exists() else feed / number / "schedule.json").read_text())
        programmes = ET.parse(feed / "xmltv" / f"{identity}.xml").findall("programme")
        airings = []
        for row, programme in zip(schedule, programmes, strict=True):
            finish = datetime.fromisoformat(row["finish"]).timestamp()
            if finish > now:
                icon = programme.find("icon")
                airings.append(dict(start=datetime.fromisoformat(row["start"]).timestamp(),
                                    planned=row.get("planned", False),
                                    finish=finish, title=programme.findtext("title") or "Untitled Episode",
                                    description=programme.findtext("desc"),
                                    creator=programme.findtext("sub-title"),
                                    thumbnail=icon.get("src") if icon is not None else None,
                                    url="https://www.youtube.com/watch?v=" + quote(row["video"])))
        if airings:
            channels.append(dict(number=number, id=identity, name=channel["name"], airings=airings))
    return dict(now=now, channels=channels)
