"""Authenticated resource handlers. Return JSON values, raise ValueError for bad input."""
import availability
import configuration
from . import onboarding


def dispatch(root, method, path, query, body):
    if method == "GET" and path == "/api/application":
        import application
        return application.status(root)

    if path == "/api/onboarding" and method == "GET":
        return onboarding.review(root)
    if path == "/api/onboarding" and method == "POST":
        return onboarding.review(root, body)
    if method == "GET" and path == "/api/availability":
        return availability.read(root, configuration.load(root))
    raise LookupError(path)
