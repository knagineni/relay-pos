"""Rule-based intent detection and graph routing."""

import re

from relay.knowledge.index import CODE, trade_in_question


def asks_for_policy(text):
    """Protect explicit lookups and informational trade-in questions from cart routing."""
    t = text.lower()
    if any(prefix != "ac" for prefix, _ in CODE.findall(t)) or re.search(
        r"\b(?:policy|policies|terms and conditions)\b", t
    ):
        return True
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
    if re.search(r"\b(?:plan only|keep my|own phone|byod)\b", t):
        return "plan"
    if re.search(r"\b(?:upgrades?|phones?|handsets?|devices?|trade[ -]?in)\b", t):
        return "upgrade"
    return "plan" if re.search(r"\bplans?\b", t) else "deal"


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
    if re.search(
        r"failed|diagnose|receipt|timeout|timed out|order status|activation|troubleshoot|stuck|support",
        t,
    ):
        return "support"
    if re.search(r"eligible|eligibility|locked|qualify|can i upgrade", t):
        return "eligibility"
    if re.search(r"policy|how do|why|promotion|rules|what if", t):
        return "policy"
    if re.search(r"in stock|inventory|stock level|available phones|devices available", t):
        return "inventory"
    if re.search(r"add .*line|new line|activate .*line", t):
        return "add"
    if re.search(r"upgrade|new phone|replace|trade.in", t):
        return "upgrade"
    if re.search(r"cheaper|lower|change .*plan|save|switch|compare|best plan|recommend", t):
        return "plan"
    if re.search(r"bill|paying|how much|current plan|spend", t):
        return "bill"
    return "policy"


def route(s):
    return "products" if s["intent"] in ("upgrade", "plan", "add", "inventory", "deal") else "knowledge"
