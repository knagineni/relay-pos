"""Credentials and scope for the private service APIs."""

import os
import secrets

from fastapi import HTTPException, Request
from pydantic import Field

from relay.contracts import ValidatedPayload

COMMERCE_TOKEN_ENV = "RELAY_COMMERCE_TO_COPILOT_TOKEN"
COPILOT_TOKEN_ENV = "RELAY_COPILOT_TO_COMMERCE_TOKEN"


class AccountScope(ValidatedPayload):
    store: str = Field(pattern=r"^[a-z0-9_]{1,32}$")
    account: str = Field(min_length=1, max_length=40)
    actor: str = Field(min_length=1, max_length=255)
    verification: str | None = Field(default=None, max_length=40)


def service_token(name):
    value = os.getenv(name, "")
    if len(value) < 32 or not value.isascii() or any(ch.isspace() for ch in value):
        raise RuntimeError(f"Set {name} to a distinct service token of at least 32 characters")
    return value


def copilot_tokens():
    """Return the Commerce sender's token followed by the Copilot sender's token."""
    commerce = service_token(COMMERCE_TOKEN_ENV)
    copilot = service_token(COPILOT_TOKEN_ENV)
    if commerce == copilot:
        raise RuntimeError("Use different credentials in each service direction")
    return commerce, copilot


def require_service(request: Request, token: str):
    authorization = request.headers.get("Authorization", "")
    if not secrets.compare_digest(authorization.encode(), ("Bearer " + token).encode()):
        raise HTTPException(401, "Service authorization required.")
