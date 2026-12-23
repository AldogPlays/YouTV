"""Authenticated resource handlers. Return JSON values, raise ValueError for bad input."""
import availability
import configuration


def dispatch(root, method, path, query, body):
    if method == "GET" and path == "/api/application":
        import application
        return application.status(root)
    if method == "GET" and path == "/api/availability":
        return availability.read(root, configuration.load(root))
    raise LookupError(path)
