"""Authenticated resource handlers. Return JSON values, raise ValueError for bad input."""
import availability
import configuration
import youtube_session
from . import onboarding


def dispatch(root, method, path, query, body):
    if path == "/api/youtube":
        return youtube_session.status() if method == "GET" else youtube_session.change(body)
    if path == "/api/onboarding" and method == "GET":
        return onboarding.review(root)
    if path == "/api/onboarding" and method == "POST":
        return onboarding.review(root, body)
    if method == "GET" and path == "/api/availability":
        return availability.read(root, configuration.load(root))
    raise LookupError(path)
