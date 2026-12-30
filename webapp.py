"""Single-worker ASGI factory for an isolated demonstration."""

import os

from relay.api.workspace_app import create_app
from relay.policies.checks import check
from relay.policies.index import Index


def factory():
    db = Index(os.getenv("RELAY_MODE", "preview"))
    check(db)
    return create_app(db)
