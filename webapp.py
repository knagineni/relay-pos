"""Single-worker ASGI factory for an isolated demonstration."""

import os

from relay.api.workspace_app import create_app
from relay.policies.index import Index


def factory():
    return create_app(Index(os.getenv("RELAY_MODE", "preview")))
