"""Authenticated resource handlers. Return JSON values, raise ValueError for bad input."""


def dispatch(root, method, path, query, body):
    raise LookupError(path)
