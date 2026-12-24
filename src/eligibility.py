"""Channel policy for new Episode downloads and Airings."""
from datetime import UTC, date, datetime

FORMATS = {"videos": True, "shorts": False, "streams": False}
OPTIONS = {"min_seconds", "max_seconds", "from_date", "to_date", "include", "exclude"}


def validate_exclusions(videos):
    import library
    if not isinstance(videos, list) or any(
            not isinstance(v, str) or not library.ID.fullmatch(v) for v in videos):
        raise ValueError("Invalid excluded Episode IDs.")


def validate(channel):
    validate_exclusions(channel.get("excluded", []))
    if type(channel.get("allow_restricted", True)) is not bool:
        raise ValueError("Choose whether to allow age-restricted Episodes.")
    assignments = channel.get("filters", {})
    if not isinstance(assignments, dict) or assignments.keys() - set(channel["sources"]):
        raise ValueError("Choose an assigned Source.")
    for rules in assignments.values():
        if not isinstance(rules, dict) or rules.keys() - FORMATS.keys() - OPTIONS:
            raise ValueError("Invalid Source filters.")
        for key in FORMATS:
            if key in rules and type(rules[key]) is not bool:
                raise ValueError("Select video formats using the checkboxes.")
        for key in ("min_seconds", "max_seconds"):
            if key in rules and (type(rules[key]) is not int or rules[key] < 0):
                raise ValueError("Enter a whole number of seconds, zero or greater.")
        for key in ("from_date", "to_date"):
            if key in rules:
                value = rules[key]
                try:
                    if date.fromisoformat(value).isoformat() != value:
                        raise ValueError
                except (ValueError, TypeError):
                    raise ValueError("Enter a valid upload date (YYYY-MM-DD).") from None
        for low, high, name in (("min_seconds", "max_seconds", "duration"),
                                ("from_date", "to_date", "upload date")):
            if low in rules and high in rules and rules[low] > rules[high]:
                raise ValueError(f"Minimum {name} cannot exceed maximum {name}.")
        for key in ("include", "exclude"):
            words = rules.get(key, [])
            if not isinstance(words, list) or any(
                    not isinstance(w, str) or not w.strip() for w in words):
                raise ValueError("Enter a list of keywords.")


def published(item):
    if item.get("timestamp") is not None:
        return int(item["timestamp"])
    if item.get("upload_date"):
        day = datetime.strptime(item["upload_date"], "%Y%m%d")
        return int(day.replace(tzinfo=UTC).timestamp())


def kind(item, tab="videos"):
    if item.get("is_live") or item.get("live_status") in ("is_live", "is_upcoming", "post_live"):
        return "live"
    if item.get("was_live") or item.get("live_status") == "was_live":
        return "streams"
    if item.get("is_short") or "/shorts/" in (item.get("url") or item.get("webpage_url") or ""):
        return "shorts"
    return tab


def tabs(source, channels):
    yield source, "videos"
    if "/playlist?" in source:
        return
    base = source.rstrip("/").removesuffix("/videos")
    for tab in ("shorts", "streams"):
        if any(c.get("filters", {}).get(source, {}).get(tab) for c in channels):
            yield base + "/" + tab, tab


def eligible(channel, source, row):
    if row["video"] in channel.get("excluded", ()) or row["video"] in channel.get("global_excluded", ()):
        return False
    rules = channel.get("filters", {}).get(source, {})
    if row["restricted"] and not channel.get("allow_restricted", True):
        return False
    kind = row["kind"]
    if not rules.get(kind, FORMATS.get(kind, False)):
        return False
    if "min_seconds" in rules or "max_seconds" in rules:
        duration = row["duration"]
        if not duration or duration < rules.get("min_seconds", 0) * 1000:
            return False
        if "max_seconds" in rules and duration > rules["max_seconds"] * 1000:
            return False
    if "from_date" in rules or "to_date" in rules:
        if row["published"] is None:
            return False
        day = datetime.fromtimestamp(row["published"], UTC).date().isoformat()
        if day < rules.get("from_date", day) or day > rules.get("to_date", day):
            return False
    title = (row["title"] or "").casefold()
    if rules.get("include") and not any(w.strip().casefold() in title for w in rules["include"]):
        return False
    return not any(w.strip().casefold() in title for w in rules.get("exclude", []))
