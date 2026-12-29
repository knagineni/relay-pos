"""Single-worker ASGI factory for an isolated demonstration."""

import os

from relay.api.application import create_app
from relay.knowledge.checks import check
from relay.knowledge.index import Index


def factory():
    db = Index(os.getenv("RELAY_MODE", "preview"))
    check(db)
    return create_app(db)
