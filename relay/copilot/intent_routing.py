"""Rule-based intent detection and graph routing."""

import re

from relay.policies.index import CODE, trade_in_question

from .sales_plan import PLAN_REQUEST

POLICY_PREFIXES = {"act", "bill", "ord", "promo", "upg"}
RETAIL_CONTEXT = re.compile(
    r"\b(?:wireless|e-?sim|phone plans?|device upgrades?|upgrades?|trade[ -]?in|"
    r"orders?|receipts?|checkout|activation|provisioning|monthly bill|rate plans?|hotspot|bill credits?|"
    r"store inventory|stock levels?|promotions?|carrier|BYOD)\b", re.IGNORECASE,
)


def asks_for_policy(text):
    """Protect explicit lookups and informational trade-in questions from cart routing."""
    t = text.lower()
    if any(prefix in POLICY_PREFIXES for prefix, _ in CODE.findall(t)):
        return True
    if re.search(r"\b(?:policy|policies|terms and conditions)\b", t):
        return bool(RETAIL_CONTEXT.search(t) or re.search(
            r"\b(?:show|list|find|search|lookup|review) (?:relay |retail |store )?policies\b", t,
        ))
    return bool(
        re.search(r"\b(?:can i|can we|how|what|does|do you|could i)\b", t)
        and trade_in_question(t)
        and not re.search(r"\b(?:upgrade|add a line|build a cart)\b", t)
    )


def deal_intent(text):
    t = text.lower()
    if not re.search(r"\b(?:deals?|best value|best price|best bang for my buck)\b", t):
        return None
    if re.search(r"\b(?:order|failed|receipt|inventory|stock level|eligibility)\b", t):
        return None
    if re.search(r"\b(?:new line|add .*line)\b", t):
        return "add"
    if re.search(r"\b(?:plan only|keep my|own (?:phone|device)|byod)\b", t):
        return "plan"
    if re.search(r"\b(?:upgrades?|phones?|handsets?|devices?|equipment|trade[ -]?in)\b", t):
        return "upgrade"
    if re.search(r"\b(?:wireless|data|monthly bill|plans?)\b|\b\d+\s*gb\b", t):
        return "plan" if re.search(r"\bplans?\b", t) else "deal"
    if re.fullmatch(
        r"(?:(?:what is|what's|show me|find me) )?(?:(?:a|the) )?"
        r"(?:good deal|best deal|best value|best price|best bang for my buck)"
        r"(?: (?:with \d+\s*gb|(?:under|below|at most) \$\d+(?:\.\d{1,2})?))?",
        t.strip().rstrip("?.!"),
    ):
        return "deal"
    return None


def classify(text):
    t = text.lower().strip().rstrip("?.!")
    if re.fullmatch(r"(?:please )?(?:explain(?: that| more| it)?|elaborate|tell me more|why)", t):
        return "followup"
    if re.search(
        r"\b(?:what|which) (?:ai |language |llm )?(?:model|llm|ai) "
        r"(?:are you|do you|is (?:the )?copilot|is running|is active|powers you)"
        r"|\b(?:your (?:ai |language )?model|are you (?:using |running )?(?:gemma|an? llm|ai)|"
        r"are you an? (?:ai|llm)|what powers you|is gemma (?:enabled|running|active))\b",
        t,
    ):
        return "model"
    if asks_for_policy(t):
        return "policy"
    if deal := deal_intent(t):
        return deal
    if re.search(r"\b(?:activate .*line|new line activation)\b", t):
        return "add"
    if re.search(r"\b(?:receipt|order status|activation|provisioning|e-?sim)\b", t) or (
        RETAIL_CONTEXT.search(t) and re.search(r"\b(?:failed|diagnose|timeout|timed out|troubleshoot|stuck|support)\b", t)
    ):
        return "support"
    if re.search(r"\b(?:eligible|eligibility|account locked|qualify|can i upgrade)\b", t):
        return "eligibility"
    if re.search(r"\b(?:how do|why|promotion|rules|what if)\b", t) and RETAIL_CONTEXT.search(t):
        return "policy"
    if re.search(r"\b(?:in stock|inventory|stock levels?|available phones|devices available)\b", t) or t in {"phones", "devices"}:
        return "inventory"
    if re.search(r"\b(?:add .*line|new (?:wireless )?line)\b", t):
        return "add"
    if re.search(r"\b(?:upgrade|new phone|replace .*phone|trade[ -]?in)\b", t):
        return "upgrade"
    if PLAN_REQUEST.search(t):
        return "plan"
    if re.search(r"\b(?:cheaper|lower|change|save|switch|compare|best|recommend)\b", t) and re.search(
        r"\b(?:wireless|phone|mobile|data|plan|bill)\b", t,
    ):
        return "plan"
    if re.search(r"\b(?:my bill|monthly bill|bill for|billing|current plan)\b", t) or t == "bill":
        return "bill"
    return "out_of_scope"


def route(s):
    return "products" if s["intent"] in ("upgrade", "plan", "add", "inventory", "deal") else "knowledge"
