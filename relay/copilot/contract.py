"""Paths and request bodies shared by the private Commerce and Copilot APIs."""

from pydantic import Field

from relay.api.schemas import Question
from relay.pos.models import Strict
from relay.service_auth import Scope

GEMMA_PATH = "/internal/v1/gemma"
RUNS_PATH = "/internal/v1/runs"
RECENT_RUNS_PATH = RUNS_PATH + "/recent"
RUN_LOOKUP_PATH = RUNS_PATH + "/lookup"
TOOLS_PREFIX = "/internal/v1/copilot/tools/"


class RunRequest(Strict):
    scope: Scope
    question: Question


class RunLookup(Strict):
    scope: Scope
    run: str = Field(min_length=1, max_length=40)
