"""Channel readiness for the last successfully published guide."""
import json


def describe(channel, playable=0, *, refresh_failed=False, error=None):
    if not channel.get("enabled", True):
        state, cause = "disabled", "Channel is disabled."
    elif error:
        state, cause = "failed", error
    elif playable:
        state = "on-air"
        cause = "Source refresh failed. Playing cached Episodes." if refresh_failed else "Guide published."
    elif not channel["sources"]:
        state, cause = "empty", "Add a Source to start programming."
    elif refresh_failed:
        state, cause = "failed", "Source refresh failed. No playable Episodes yet."
    else:
        state, cause = "preparing", "Waiting for the first playable Episode."
    return dict(state=state, cause=cause, playable=playable)


def read(root, channels):
    try:
        statuses = json.loads((root / "current/availability.json").read_text())
    except FileNotFoundError:
        statuses = {}
    result = []
    for channel in channels:
        number = channel["number"]
        status = statuses.get(str(number))
        if not status or not channel.get("enabled", True) or status["state"] == "disabled":
            status = describe(channel)
        result.append(dict(number=number, name=channel["name"], **status))
    return result
