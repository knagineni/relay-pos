"""Paths and request bodies shared by the private Commerce and Copilot APIs."""

from pydantic import Field

from relay.contracts import ValidatedPayload
from relay.access.service_credentials import AccountScope

GEMMA_PATH = "/internal/v1/gemma"
RUNS_PATH = "/internal/v1/runs"
RECENT_RUNS_PATH = RUNS_PATH + "/recent"
RUN_LOOKUP_PATH = RUNS_PATH + "/lookup"
TOOLS_PREFIX = "/internal/v1/copilot/tools/"


class CopilotQuestion(ValidatedPayload):
    previous_run: str | None = Field(default=None, max_length=40)
    question: str = Field(min_length=1, max_length=500)
    account: str = Field(min_length=1, max_length=40)
    line: str = Field(default="", max_length=24)
    sale: str | None = Field(default=None, max_length=40)
    gemma: bool = False


class RunRequest(ValidatedPayload):
    scope: AccountScope
    question: CopilotQuestion


class RunLookup(ValidatedPayload):
    scope: AccountScope
    run: str = Field(min_length=1, max_length=40)
