"""A cart records proposed changes to one wireless account."""

from typing import Literal

from pydantic import Field

from relay.contracts import ValidatedPayload


class LineChange(ValidatedPayload):
    action: Literal["upgrade", "add", "plan"]
    line: str = Field(default="", max_length=20)
    sku: Literal["air", "arc", "nova", "mini", "own"]
    plan: Literal["Core", "Plus", "Ultra"]
    trade: Literal["none", "good", "fair"] = "none"
    promo: bool = False


class CartDraft(ValidatedPayload):
    account: str = Field(max_length=40)
    items: list[LineChange] = Field(min_length=1, max_length=5)
    scenario: Literal[
        "normal",
        "changed",
        "timeout",
        "decline",
        "activation",
        "unknown",
        "stockout",
        "order",
        "provision",
        "reject",
    ] = "normal"
