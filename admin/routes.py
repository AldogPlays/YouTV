"""Authenticated resource handlers. Return JSON values, raise ValueError for bad input."""
from . import onboarding


def dispatch(root, method, path, query, body):
    if path == "/api/onboarding" and method == "GET":
        return onboarding.review(root)
    if path == "/api/onboarding" and method == "POST":
        return onboarding.review(root, body)
    raise LookupError(path)
