"""Authenticated resource handlers. Return JSON values, raise ValueError for bad input."""
from contextlib import closing
import downloads
import library
import availability
import configuration


def dispatch(root, method, path, query, body):
    if method == "GET" and path == "/api/availability":
        return availability.read(root, configuration.load(root))
    if method == "GET" and path == "/api/downloads":
        with closing(library.connect(root)) as db:
            return downloads.activity(db)
    raise LookupError(path)
