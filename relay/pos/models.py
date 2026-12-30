"""Validated sale drafts and domain errors."""

from typing import Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field


def new_reference(prefix):
    return f"{prefix}-{uuid4().hex[:12].upper()}"


class Invalid(ValueError):
    pass


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Item(Strict):
    action: Literal["upgrade", "add", "plan"]
    line: str = Field(default="", max_length=20)
    sku: Literal["air", "arc", "nova", "mini", "own"]
    plan: Literal["Core", "Plus", "Ultra"]
    trade: Literal["none", "good", "fair"] = "none"
    promo: bool = False


class Draft(Strict):
    account: str = Field(max_length=40)
    items: list[Item] = Field(min_length=1, max_length=5)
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
