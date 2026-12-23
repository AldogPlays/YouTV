"""Authenticated resource handlers. Return JSON values, raise ValueError for bad input."""


def dispatch(root, method, path, query, body):
    if method == "GET" and path == "/api/application":
        import application
        return application.status(root)
    raise LookupError(path)
