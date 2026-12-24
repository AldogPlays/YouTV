"""Keep withdrawn Airings protected across feed slot reuse and scheduler restarts."""
from datetime import datetime

import library
import timeline


def withdraw(db, root, active, clock):
    # Capture deadlines before swapping the feed, including Channels disabled
    # before deletion. A failed publication must leave pool ownership intact.
    numbers = {r[0] for r in db.execute("SELECT channel FROM deletions WHERE release IS NOT NULL")}
    numbers.update(int(p.name) for p in (root / "current").glob("[0-9]*") if p.name.isdigit())
    with db:
        db.execute("DELETE FROM withdrawn WHERE finish<=?", (clock.timestamp(),))
        for number in numbers - active:
            rows = timeline.previous(root, number)
            if rows:
                timeline.remember(root / str(number), rows, clock)
            for row in rows:
                finish = datetime.fromisoformat(row["finish"]).timestamp()
                if finish > clock.timestamp():
                    db.execute("""INSERT INTO withdrawn VALUES (?, ?, ?)
                        ON CONFLICT(channel,video) DO UPDATE SET finish=max(finish,excluded.finish)""",
                               (number, row["video"], finish))
    return numbers - active


def cleanup(db, root, withdrawn):
    for number in withdrawn:
        request = db.execute("SELECT * FROM deletions WHERE channel=?", (number,)).fetchone()
        if request is None:
            continue
        protected = {r[0] for r in db.execute("SELECT video FROM withdrawn WHERE channel=?", (number,))}
        if request["release"]:
            for row in library.members(db, number):
                if row["video"] not in protected:
                    library.release(db, root, number, row)
        if protected:
            continue
        history = root / str(number) / "history.sqlite3"
        if request["erase"]:
            history.unlink(missing_ok=True)
        with db:
            # Retained files remain reusable from the Catalogue, independent
            # of this number and without a phantom owner in storage accounting.
            db.execute("DELETE FROM pool WHERE channel=?", (number,))
            if history.exists():
                db.execute("UPDATE deletions SET release=NULL WHERE channel=?", (number,))
            else:
                db.execute("DELETE FROM deletions WHERE channel=?", (number,))
