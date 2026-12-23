"""Global storage and download defaults. A zero bandwidth limit means unlimited."""
import shutil
import configuration

from library import GIB


def _preset(limit, budget, transfers, speed):
    return dict(global_gib=limit, cache_gib=budget, concurrency=transfers,
                bandwidth_mib=speed, reserve_gib=20)


PRESETS = {
    "Conservative": _preset(30, 10, 1, 5),
    "Balanced": _preset(100, 25, 2, 10),
    "Large NAS": _preset(1024, 100, 3, 0),
}


def volume(root, values):
    free = shutil.disk_usage(root).free
    warning = ""
    if (values["global_gib"] + values["reserve_gib"]) * GIB > free:
        warning = "The limit and reserve exceed available space. Downloads may pause early."
    return dict(location=str(root.resolve()), free_bytes=free, warning=warning)


def load(root):
    values = configuration.settings(root, "preferences")
    values.pop("step", None)
    return PRESETS["Conservative"] | values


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
