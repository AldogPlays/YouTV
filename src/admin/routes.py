"""Authenticated resource handlers. Return JSON values, raise ValueError for bad input."""
from contextlib import closing
import downloads
import preferences
import storage
import library
import availability
import configuration
import youtube_session
from . import channels, discovery, guide, health, onboarding, sources
from . import backups, catalogue, notifications


def dispatch(root, method, path, query, body):
    if path == "/api/restore" and method == "POST":
        return backups.restore(root, body)
    if path == "/api/backup" and method == "GET":
        return configuration.export(root, query.get("id", [None])[0])
    if path == "/api/backups" and method == "GET":
        return configuration.backups(root)
    if path == "/api/library" and method == "POST":
        catalogue.change(root, body)
        downloads.wake.set()
        return {"saved": True}
    if path == "/api/library" and method == "GET":
        return catalogue.listing(root, query)
    if path == "/api/guide" and method == "GET":
        return guide.listing(root)
    if path == "/api/notifications":
        return notifications.check(root, body if method == "POST" else None)
    if path == "/api/health" and method == "GET":
        return health.status(root)
    if path == "/api/discovery" and method == "POST":
        return discovery.listing(body)
    if method == "POST" and path == "/api/channels/deletion":
        return channels.deletion(root, body)
    if path == "/api/sources" and method == "POST":
        return sources.change(root, body)
    if path == "/api/programming":
        if method == "POST":
            channels.programming(root, body)
        return preferences.programming(root)
    if path == "/api/channels":
        if method == "POST":
            channels.change(root, body)
        return channels.listing(root)

    if path == "/api/youtube":
        return youtube_session.status() if method == "GET" else youtube_session.change(body)
    if path == "/api/application":
        import application
        if method == "POST":
            if body != {"acknowledge": True}:
                raise ValueError("Confirm the guide refresh.")
            (root / ".refresh-guide").unlink(missing_ok=True)
        return application.status(root)

    if path == "/api/onboarding" and method == "GET":
        return onboarding.review(root)
    if path == "/api/onboarding" and method == "POST":
        return onboarding.review(root, body)
    if method == "GET" and path == "/api/availability":
        return availability.read(root, configuration.load(root))
    if method == "GET" and path == "/api/population":
        with closing(library.connect(root)) as db:
            return library.population(db, root, configuration.load(root))
    if path == "/api/storage":
        if method == "POST":
            preferences.save_storage(root, body)
            downloads.wake.set()
        with closing(library.connect(root)) as db:
            return storage.review(db, root, configuration.load(root))
    if path == "/api/download-settings":
        values = preferences.policy(root, body if method == "POST" else None)
        if method == "POST":
            downloads.wake.set()
        return values
    if path == "/api/downloads" and method in ("GET", "POST"):
        enabled_sources = dict.fromkeys(s for c in configuration.load(root) if c.get("enabled", True)
                                for s in c["sources"])
        with closing(library.connect(root)) as db:
            if method == "POST":
                downloads.change(db, body, enabled_sources)
            policy = preferences.policy(root)
            return downloads.activity(db, enabled_sources, scan_hours=policy["scan_hours"],
                                      auto_retry=policy["auto_retry"])
    raise LookupError(path)
