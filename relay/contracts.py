"""Validation, rule errors and reference IDs shared across Relay services."""

from uuid import uuid4

from pydantic import BaseModel, ConfigDict


def new_reference(prefix):
    return f"{prefix}-{uuid4().hex[:12].upper()}"


class RuleViolation(ValueError):
    pass


class ValidatedPayload(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
