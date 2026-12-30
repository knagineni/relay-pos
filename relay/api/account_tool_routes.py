"""Private read-only Commerce API for the Copilot service."""

from typing import Literal

from fastapi import HTTPException, Request
from pydantic import Field

from relay.copilot.contracts import TOOLS_PREFIX
from relay.contracts import RuleViolation, ValidatedPayload
from relay.commerce.cart import LineChange
from relay.access.service_credentials import AccountScope, require_service
from relay.commerce.account_queries import AccountTools


class ToolRequest(ValidatedPayload):
    scope: AccountScope
    items: list[LineChange] | None = Field(default=None, min_length=1, max_length=5)
    question: str | None = Field(default=None, min_length=1, max_length=500)
    sale_id: str | None = Field(default=None, min_length=1, max_length=40)


Tool = Literal[
    "account_summary", "store_catalog", "check_stock", "find_eligible_offers",
    "preview_cart", "search_policies", "inspect_order",
]
TOOL_ARGUMENTS = {"preview_cart": {"items"}, "search_policies": {"question"}, "inspect_order": {"sale_id"}}


def attach(api, index, store, access, token):
    @api.post(TOOLS_PREFIX + "{tool}", include_in_schema=False)
    def invoke(request: Request, tool: Tool, body: ToolRequest):
        require_service(request, token)
        scope = body.scope
        if scope.store != store.store_id:
            raise HTTPException(403, "Wrong store.")
        if access.restricted:
            try:
                with store.tx(False) as db:
                    store.validate_verification(db, scope.actor, scope.account, scope.verification or "")
            except RuleViolation as exc:
                raise HTTPException(403, "Account verification expired.") from exc

        kwargs = body.model_dump(exclude={"scope"}, exclude_none=True)
        if kwargs.keys() != TOOL_ARGUMENTS.get(tool, set()):
            raise HTTPException(422, "Invalid arguments for this tool.")
        tools = AccountTools(store, index, scope.account)
        return getattr(tools, tool)(**kwargs)
