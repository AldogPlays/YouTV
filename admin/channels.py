"""Manage Channel identity separately from its programming and Sources."""
import availability
import configuration


def listing(root):
    channels = configuration.load(root)
    return [dict(channel, **status) for channel, status in
            zip(channels, availability.read(root, channels))]


def change(root, body):
    number = body.get("number")
    action = body.get("action")
    if type(number) is not int or not 1 <= number <= 2**53 - 1:
        raise ValueError("Enter a positive whole Channel number.")
    if action in ("create", "rename") and body.keys() == {"action", "number", "name"}:
        name = body["name"]
        if not isinstance(name, str) or not name.strip() or not name.isprintable():
            raise ValueError("Enter a Channel name without control characters.")
        changes = {"name": name.strip()}
    elif action in ("enable", "disable") and body.keys() == {"action", "number"}:
        changes = {"enabled": action == "enable"}
    else:
        raise ValueError("Invalid Channel action or fields.")
    with configuration.edit(root) as channels:
        if action == "create":
            channels.append(dict(number=number, sources=[], **changes))
            return
        channel = next((c for c in channels if c["number"] == number), None)
        if channel is None:
            raise ValueError("Channel no longer exists.")
        channel.update(changes)
