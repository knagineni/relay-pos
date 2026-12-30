"""HTTP request models."""

from typing import Literal

from pydantic import BaseModel, Field

from relay.contracts import ValidatedPayload
from relay.commerce.cart import CartDraft


class NewAccountRequest(ValidatedPayload):
    name: str = Field(min_length=2, max_length=50)
    region: Literal["WEST", "EAST"]


class SaveQuoteRequest(ValidatedPayload):
    draft: CartDraft
    run: str | None = Field(default=None, max_length=40)
    key: str = Field(pattern=r"^S-[0-9a-f]{24}$")


class QuoteDecision(ValidatedPayload):
    version: int = Field(ge=1, le=2)
    consent: bool = Field(default=False, strict=True)
    decision: Literal["approve", "decline"]


class PolicySearchRequest(BaseModel):
    query: str = Field(min_length=1, max_length=500)
    region: str = "EAST"
    topic: str = ""
    on: str | None = None
    limit: int = Field(default=4, ge=1, le=10)
    gemma: bool = False


class AccountVerificationRequest(ValidatedPayload):
    account: str = Field(min_length=1, max_length=40)
    code: str = Field(min_length=1, max_length=40)
