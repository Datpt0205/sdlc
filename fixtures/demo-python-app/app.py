"""Demo app cho golden vertical slice — router mini, zero dependency."""

ROUTES = {}


def route(path):
    def register(fn):
        ROUTES[path] = fn
        return fn

    return register


@route("/hello")
def hello() -> dict:
    return {"message": "hello"}


def handle(path):
    """Trả (status_code, body) cho một path."""
    fn = ROUTES.get(path)
    if fn is None:
        return 404, {"error": "not found"}
    return 200, fn()
