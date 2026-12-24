"""Manage Channel identity separately from its programming and Sources."""
import application
import library
import storage
import availability
import configuration


def listing(root):
    channels = configuration.load(root)
    return [dict(channel, **status) for channel, status in
            zip(channels, availability.read(root, channels))]


def change(root, body):
    number = body.get("number")
    action = body.get("action")
    if not configuration.valid_number(number):
        raise ValueError("Enter a positive whole Channel number.")
    if action in ("create", "rename") and body.keys() == {"action", "number", "name"}:
        name = body["name"]
        if not isinstance(name, str) or not name.strip() or not name.isprintable():
            raise ValueError("Enter a Channel name without control characters.")
        changes = {"name": name.strip()}
    elif action == "branding" and body.keys() - {"logo"} == {"action", "number", "group", "description"}:
        changes = {key: body[key] for key in ("group", "description")}
    elif action in ("enable", "disable") and body.keys() == {"action", "number"}:
        changes = {"enabled": action == "enable"}
    else:
        raise ValueError("Invalid Channel action or fields.")
    with configuration.edit(root, with_db=True) as (channels, db):
        if action == "create":
            if ((root / str(number) / "history.sqlite3").exists()
                    or db.execute("SELECT 1 FROM pool WHERE channel=?", (number,)).fetchone()):
                raise ValueError("Channel number reserved for retained data. Choose another number.")
            channels.append(dict(number=number, sources=[], **changes))
            return
        channel = next((c for c in channels if c["number"] == number), None)
        if channel is None:
            raise ValueError("Channel no longer exists.")
        if action == "branding" and "logo" in body:
            if body["logo"] is None:
                channel.pop("logo", None)
            else:
                channel["logo"] = body["logo"]
        channel.update(changes)


def deletion(root, body):
    number = body.get("number")
    release = body.get("release", True)
    erase = body.get("erase", False)
    if (type(number) is not int or body.keys() - {"number", "confirm", "release", "erase"}
            or type(release) is not bool or type(erase) is not bool):
        raise ValueError("Invalid deletion request.")
    with configuration.edit(root, with_db=True) as (channels, db):
        channel = next((c for c in channels if c["number"] == number), None)
        if channel is None:
            raise ValueError("Channel no longer exists.")
        members = library.members(db, number)
        owners = storage.ownership(db)
        exclusive = sum(row["bytes"] for row in members if len(owners[row["video"]]) == 1)
        # A replacement can have identical settings and media at this number.
        epoch = db.execute("SELECT value FROM configuration WHERE key='deletion_epoch'").fetchone()
        files = [(r["video"], r["bytes"], sorted(owners[r["video"]])) for r in members]
        token = application.revision([epoch[0] if epoch else None, channel, files])
        if body.keys() == {"number"}:
            return dict(name=channel["name"], sources=len(channel["sources"]), episodes=len(members),
                        exclusive_bytes=exclusive, token=token)
        if body.get("confirm") != token:
            raise ValueError("Review the current Channel before confirming deletion.")
        db.execute("INSERT INTO deletions VALUES (?, ?, ?)", (number, release, erase))
        db.execute("INSERT OR REPLACE INTO configuration VALUES ('deletion_epoch', hex(randomblob(16)))")
        channels.remove(channel)
        return {"deleted": number}


def programming(root, body):
    changes = {k: v for k, v in body.items() if k != "number"}
    if not changes or changes.keys() - {"cache_gib", "height", "freshness"}:
        raise ValueError("Unknown programming setting.")
    if "number" not in body:
        configuration.validate_programming(changes)
        configuration.settings(root, "preferences", changes)
        return
    number = body["number"]
    with configuration.edit(root) as channels:
        channel = next((c for c in channels if c["number"] == number), None)
        if channel is None or type(number) is not int:
            raise ValueError("Select an existing Channel.")
        for key, value in changes.items():
            if value is None:
                channel.pop(key, None)
            else:
                channel[key] = value
