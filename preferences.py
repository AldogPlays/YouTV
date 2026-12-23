"""Global storage and download defaults. A zero bandwidth limit means unlimited."""
import shutil
import re
import configuration

import library


def _preset(limit, budget, transfers, speed):
    return dict(global_gib=limit, cache_gib=budget, concurrency=transfers,
                bandwidth_mib=speed, reserve_gib=20)


PRESETS = {
    "Conservative": _preset(30, 10, 1, 5),
    "Balanced": _preset(100, 25, 2, 10),
    "Large NAS": _preset(1024, 100, 3, 0),
}


def volume(root, values, retained=0):
    free = shutil.disk_usage(root).free
    warning = ""
    if max(0, values["global_gib"] * library.GIB - retained) + values["reserve_gib"] * library.GIB > free:
        warning = "The limit and reserve exceed available space. Downloads may pause early."
    return dict(location=str(root.resolve()), free_bytes=free, warning=warning)


def load(root):
    values = configuration.settings(root, "preferences")
    values.pop("step", None)
    return PRESETS["Conservative"] | values


def save_storage(root, changes):
    values = load(root)
    fields = {k: values[k] for k in PRESETS["Conservative"]}
    validate(fields | changes)
    configuration.settings(root, "preferences", dict(changes, storage_pending=False))


def validate(values):
    if not isinstance(values, dict) or values.keys() != PRESETS["Conservative"].keys():
        raise ValueError("Review the storage and download fields.")
    for key, value in values.items():
        if type(value) not in (int, float) or not 0 <= value <= 1000000:
            raise ValueError(f"Invalid number for {key}.")
    if not 0 < values["cache_gib"] <= 10000 or values["global_gib"] <= 0:
        raise ValueError("Enter a positive storage limit and a Channel budget up to 10000 GiB.")
    if type(values["concurrency"]) is not int or not 1 <= values["concurrency"] <= 32:
        raise ValueError("Choose between 1 and 32 concurrent transfers.")


POLICY = dict(concurrency=1, bandwidth_mib=5, quality=1080, scan_hours=12, target_hours=24,
              auto_retry=True, window_start="", window_end="")


def policy(root, changes=None):
    values = POLICY | load(root)
    if changes is not None:
        if not isinstance(changes, dict) or changes.keys() - POLICY.keys():
            raise ValueError("Unknown download setting.")
        values.update(changes)
        validate_policy(values)
        configuration.settings(root, "preferences", changes)
    return {k: values[k] for k in POLICY}


def validate_policy(values):
    validate({k: values[k] for k in PRESETS["Conservative"]})
    if type(values["quality"]) is not int or values["quality"] not in (480, 720, 1080, 1440, 2160):
        raise ValueError("Choose a supported download resolution.")
    if type(values["scan_hours"]) is not int or not 1 <= values["scan_hours"] <= 168:
        raise ValueError("Set the Source interval between 1 and 168 hours.")
    if type(values["target_hours"]) is not int or not 1 <= values["target_hours"] <= 8760:
        raise ValueError("Set the Unique programming hours target between 1 and 8760.")
    if type(values["auto_retry"]) is not bool:
        raise ValueError("Choose whether to retry failed downloads.")
    start, end = values["window_start"], values["window_end"]
    if (start, end) != ("", "") and (start == end or not all(
            isinstance(t, str) and re.fullmatch(r"([01][0-9]|2[0-3]):[0-5][0-9]", t)
            for t in (start, end))):
        raise ValueError("Choose different start and end times, or clear both for all day.")


def window_delay(values, now):
    """Seconds until admissions reopen, using the same UTC clock as the guide."""
    start, end = values["window_start"], values["window_end"]
    if not start:
        return 0
    def seconds(value):
        return int(value[:2]) * 3600 + int(value[3:]) * 60
    elapsed = (now - seconds(start)) % 86400
    return 0 if elapsed < (seconds(end) - seconds(start)) % 86400 else 86400 - elapsed


def programming(root):
    values = load(root)
    return dict(cache_gib=values["cache_gib"], height=values.get("height", 1080),
                freshness=values.get("freshness", 2))


def effective(root, channels):
    """Resolve missing fields for playout without materializing overrides in storage."""
    defaults = programming(root)
    global_ids = configuration.settings(root, "exclusions").get("videos", [])
    return [defaults | channel | {"global_excluded": global_ids} for channel in channels]
