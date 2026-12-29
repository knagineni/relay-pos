"""HTTP request models."""

from typing import Literal

from pydantic import BaseModel, Field

from relay.pos.models import Draft, Strict


class NewAccount(Strict):
    name: str = Field(min_length=2, max_length=50)
    region: Literal["WEST", "EAST"]


class Submit(Strict):
    draft: Draft
    run: str | None = Field(default=None, max_length=40)
    key: str = Field(pattern=r"^S-[0-9a-f]{24}$")


class Decision(Strict):
    version: int = Field(ge=1, le=2)
    consent: bool = Field(default=False, strict=True)
    decision: Literal["approve", "decline"]


class Question(Strict):
    previous_run: str | None = Field(default=None, max_length=40)
    question: str = Field(min_length=1, max_length=500)
    account: str = Field(min_length=1, max_length=40)
    line: str = Field(default="", max_length=24)
    sale: str | None = Field(default=None, max_length=40)
    gemma: bool = False


class Query(BaseModel):
    query: str = Field(min_length=1, max_length=500)
    region: str = "EAST"
    topic: str = ""
    on: str | None = None
    limit: int = Field(default=4, ge=1, le=10)
    gemma: bool = False


class Verification(Strict):
    account: str = Field(min_length=1, max_length=40)
    code: str = Field(min_length=1, max_length=40)
