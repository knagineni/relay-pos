"""Build a bounded sales plan and carry its constraints across turns."""

import re
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel

from relay.commerce.catalog import DEVICES, LEGACY_MODELS, PLANS


Action = Literal["upgrade", "add", "plan", "deal"]
LINE = re.compile(r"\b(?:L\d+-\d+|LN-[a-f0-9]{12})\b", re.IGNORECASE)
BUDGET = re.compile(
    r"\b(below|under|at most|no more than|budget(?: of| is)?|limit(?: of| is)?|maximum|up to|less than)"
    r"\s*\$?(\d+(?:,\d{3})*(?:\.\d{1,2})?)(?!\d|[.,]\d)",
    re.IGNORECASE,
)
ACCOUNT_SCOPE = re.compile(r"\b(?:entire|whole) account\b|\baccount total\b|\bmy (?:monthly )?bill\b")
LINE_SCOPE = re.compile(r"\b(?:per|each) line\b|\b(?:budget|limit) for (?:the |my )?(?:new |existing )?line\b")
MONTHLY_AMOUNT = re.compile(r"\$(\d+(?:,\d{3})*(?:\.\d{1,2})?)(?!\d|[.,]\d)")
PLAN_ALIASES = {
    alias: key
    for key, plan in PLANS.items()
    for alias in (key.lower(), plan["name"].lower(), plan["name"].split()[-1].lower())
}
PLAN_WORDS = "|".join(sorted(PLAN_ALIASES, key=len, reverse=True))
PLAN_LABELS = "|".join(plan["name"].lower() for plan in PLANS.values())
PLAN_REQUEST = re.compile(
    rf"\b({PLAN_LABELS})\b|"
    rf"\b(?:rate )?plan ({PLAN_WORDS})\b|\b({PLAN_WORDS}) (?:rate )?plan\b"
)
BUDGET_ANSWER = re.compile(
    r"\$?(\d+(?:,\d{3})*(?:\.\d{1,2})?)(?:\s*(?:/mo|a month|per month))?[.!]?"
)


class SalesPlan(BaseModel):
    actions: tuple[Action, ...]
    line: str = ""
    minimum_gb: int = 0
    maximum_monthly_cents: int | None = None
    budget_scope: Literal["account", "line", "ambiguous"] = "account"
    device: str | None = None
    requested_plan: str | None = None
    trade: Literal["none", "good", "fair"] = "none"
    own_device: bool = False
    lower_bill: bool = False
    compare_deal: bool = False
    clarify: Literal["line", "budget"] | None = None


def requested_device(text, devices, *, exact=False):
    match = re.fullmatch if exact else re.search
    for sku, device in devices.items():
        name = device["name"]
        names = [
            name,
            name.removeprefix("Google ").removeprefix("Samsung "),
            *(old for old, new in LEGACY_MODELS.items() if new == name),
        ]
        if any(match(r"\b" + re.escape(alias) + r"\b", text, re.IGNORECASE) for alias in names):
            return sku
    return None


def revise_plan(question, intent, customer, catalog, selected_line, previous=None):
    text = question.lower()
    plan = previous or SalesPlan(
        actions=("upgrade", "add") if intent == "add" and re.search(r"\bupgrade\b", text) else (intent,),
    )
    changes = {}
    lines = {line["id"].upper(): line["id"] for line in customer["lines"]}
    mentioned = {match.upper() for match in LINE.findall(text)}
    if mentioned:
        changes["line"] = lines.get(next(iter(mentioned)), "") if len(mentioned) == 1 else ""
    elif not plan.line:
        changes["line"] = lines.get(selected_line.upper(), "") if selected_line else (
            next(iter(lines.values())) if len(lines) == 1 else ""
        )

    data = re.search(r"\b(\d+)\s*gb\b", text)
    if data:
        changes["minimum_gb"] = int(data[1])
    budgets = list(BUDGET.finditer(text))
    budget = budgets[0] if budgets else None
    account_scope = bool(ACCOUNT_SCOPE.search(text))
    line_scope = bool(LINE_SCOPE.search(text))
    budget_answer = BUDGET_ANSWER.fullmatch(text) if previous and previous.clarify == "budget" else None
    amounts = MONTHLY_AMOUNT.findall(text) if account_scope or line_scope else []
    if budget and len(budgets) == 1 and len(set(amounts)) <= 1:
        cents = int(Decimal(budget[2].replace(",", "")) * 100)
        changes["maximum_monthly_cents"] = cents - int(
            budget[1].lower() in {"under", "below", "less than"}
        )
    elif not budget and len(amounts) == 1:
        changes["maximum_monthly_cents"] = int(Decimal(amounts[0].replace(",", "")) * 100)
    elif budget_answer:
        changes["maximum_monthly_cents"] = int(Decimal(budget_answer[1].replace(",", "")) * 100)
    missing_budget = (
        not budget and not amounts and plan.maximum_monthly_cents is None
        and bool(re.search(r"\b(?:budget|spending limit)\b", text))
    )
    if missing_budget or len(budgets) > 1 or len(set(amounts)) > 1 or (account_scope and line_scope):
        changes["budget_scope"] = "ambiguous"
    elif account_scope or budget_answer:
        changes["budget_scope"] = "account"
    elif line_scope:
        changes["budget_scope"] = "line"
    elif previous and previous.clarify == "budget" and budget:
        changes["budget_scope"] = "account"
    if re.search(r"\b(?:lower|reduce|cheaper|less than my|save)\b", text):
        changes["lower_bill"] = True
    model = requested_device(text, catalog["devices"])
    if model:
        changes["device"] = model
    if requested_plan := PLAN_REQUEST.search(text):
        changes["requested_plan"] = PLAN_ALIASES[next(alias for alias in requested_plan.groups() if alias)]
    if re.search(r"\b(?:no|without) (?:a )?trade[ -]?in\b", text):
        changes["trade"] = "none"
    elif re.search(r"\btrade[ -]?in\b", text):
        changes["trade"] = "fair" if re.search(r"\bfair\b", text) else "good"
    if re.search(r"\b(?:byod|own (?:phone|device))\b", text):
        changes["own_device"] = True
    if re.search(r"\b(?:deals?|best value|best price|best bang for my buck)\b", text):
        changes["compare_deal"] = True
    plan = plan.model_copy(update=changes)
    if plan.actions != ("add",) and plan.line not in lines.values():
        return plan.model_copy(update={"clarify": "line"})
    if plan.budget_scope == "ambiguous" or (
        plan.maximum_monthly_cents is not None and plan.budget_scope == "line"
    ):
        return plan.model_copy(update={"clarify": "budget"})
    return plan.model_copy(update={"clarify": None})


def responds_to_plan(text, plan):
    """Carry context only for a focused answer or a short constraint revision."""
    text = text.lower().strip().rstrip(".!?")
    if len(text) > 120:
        return False
    if re.fullmatch(r"(?:use |line )?" + LINE.pattern, text, re.IGNORECASE):
        return True
    device_change = re.fullmatch(r"use (.+) instead", text)
    if device_change:
        choice = device_change[1]
        return requested_device(choice, DEVICES, exact=True) is not None or PLAN_REQUEST.fullmatch(choice) is not None
    if re.fullmatch(r"(?:yes[, ]+)?(?:the )?(?:whole|entire) account", text):
        return plan.clarify == "budget"
    amount = re.sub(r"^(?:make (?:it|that) |keep it |now )", "", text)
    amount = re.sub(r"\s+for (?:the )?(?:whole|entire) account$|\s+(?:per month|a month)$|\s*/mo$", "", amount)
    return bool(BUDGET.fullmatch(amount) or (plan.clarify == "budget" and BUDGET_ANSWER.fullmatch(amount)))
