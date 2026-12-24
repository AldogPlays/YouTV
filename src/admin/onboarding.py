"""Resume the first-run wizard without rewriting imported Channels."""
import os
import availability
import configuration
import preferences


def review(root, body=None):
    channels = configuration.load(root)
    changes = None
    if body is not None:
        step = body.get("step")
        if step not in ("storage", "youtube", "channels", "jellyfin", "done"):
            raise ValueError("Invalid setup step.")
        changes = body.get("preferences", {})
        if "preferences" in body:
            preferences.validate(changes)
            changes = dict(changes, storage_pending=False)
        if step == "channels" and channels:
            step = "jellyfin"
        changes = {**changes, "step": step}
    saved = configuration.settings(root, "preferences", changes)
    step = saved.pop("step", "storage")
    values = {k: saved.get(k, v) for k, v in preferences.PRESETS["Conservative"].items()}
    readiness = availability.read(root, channels)
    if step == "channels" and any(row["state"] == "on-air" for row in readiness):
        step = "jellyfin"
    channels = [dict(number=c["number"], name=c["name"], cache_gib=c.get("cache_gib", values["cache_gib"]))
                for c in channels]
    return dict(feed_port=int(os.getenv("YOUTV_PORT", "8409")), step=step,
                availability=readiness, channels=channels, preferences=values,
                presets=preferences.PRESETS, **preferences.volume(root, values))
