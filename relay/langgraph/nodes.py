"""Request-scoped graph nodes shared by both execution modes."""

import asyncio
import re
from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol

from relay.gemma import MODEL, gemma_intent
from relay.pos.pricing import money

from . import pricing, support
from .plan import SalesPlan, responds_to_plan, revise_plan
from .routing import classify


class Request(Protocol):
    question: str
    account: str
    line: str
    sale: str | None
    gemma: bool
    previous_run: str | None


@dataclass
class Nodes:
    request: Request
    call: Callable
    trace: Callable
    engine: str
    prior_run: Callable

    def explain_routing(self, intent):
        if intent == "followup":
            run = self.request.previous_run
            previous = self.prior_run(self.request.account, run) if run else None
            if not previous or (
                previous["intent"] != "model" and classify(previous["question"]) != "model"
            ):
                return {
                    "intent": "clarify",
                    "reply": "What would you like me to explain? Ask about a bill, plan, "
                    "order or how the copilot works.",
                }
        mode = (
            f"You selected Gemma 4 ({MODEL}) via local Ollama. If it is unavailable, "
            "Relay falls back to rules. This status reply uses rules and does not test Ollama."
            if self.request.gemma
            else "Gemma 4 is off. I use built-in rules, with no language model for this reply."
        )
        if intent == "followup":
            detail = (
                "Rules match words in your question to a task. For example, an upgrade request "
                "starts a device and plan comparison. The POS calculates the prices."
            )
        elif self.request.gemma:
            detail = "Check the trace under each answer to see which planner ran."
        else:
            detail = "Select ‘Use Gemma 4’ to request local routing and policy summaries."
        return {"intent": "model", "reply": f"{mode} {self.engine} coordinates the steps. {detail}"}

    async def supervise(self):
        """Resolve scope, follow-up context and intent before opening account tools."""
        question = self.request.question
        accounts = re.findall(r"\bAC-[A-Z0-9]+\b", question, re.IGNORECASE)
        if any(account.upper() != self.request.account.upper() for account in accounts):
            self.trace("Scope", "Requested account differs from selected account")
            return {
                "intent": "clarify",
                "planner": "Rules",
                "reply": "Switch to the requested account and verify access before continuing.",
            }
        if self.request.previous_run and not self.request.sale:
            previous = self.prior_run(self.request.account, self.request.previous_run)
            if previous and previous.get("plan") and previous.get("status") in ("completed", "clarification"):
                plan = SalesPlan.model_validate(previous["plan"])
                if responds_to_plan(question, plan):
                    self.trace("Supervisor", "Continue the previous sales plan")
                    return {
                        "intent": plan.actions[-1],
                        "planner": "Rules",
                        "plan": plan.model_dump(),
                    }
        intent = classify(question)
        planner = "Rules"
        if not self.request.sale and intent in ("model", "followup"):
            answer = self.explain_routing(intent)
            self.trace("Supervisor", planner + " → " + answer["intent"])
            return {**answer, "planner": planner}
        if self.request.sale:
            intent = "support"
        elif intent == "out_of_scope":
            self.trace("Scope", "Request outside supported wireless retail tasks")
            return {
                "intent": intent,
                "planner": "Rules",
                "reply": "I can help with wireless sales and support. Try asking about stock, "
                "a bill, or a phone upgrade.",
            }
        elif intent in ("upgrade", "add") and re.search(r"\bupgrade\b", question, re.IGNORECASE) and re.search(
            r"\badd\b[^.!?]*\bline\b|\bnew line\b", question, re.IGNORECASE
        ):
            intent = "add"
        if self.request.gemma:
            try:
                async with asyncio.timeout(8):
                    suggested = await asyncio.to_thread(gemma_intent, self.request.question)
                if suggested == intent:
                    planner = "Gemma 4"
                else:
                    # Keep the supported route when the model suggests another tool path.
                    planner = "Rules · Gemma route rejected"
                    self.trace("Routing", f"Gemma suggested {suggested}; using supported route {intent}")
            except (OSError, ValueError, TypeError, KeyError):
                planner = "Rules · Gemma unavailable"
        self.trace("Supervisor", planner + " → " + intent)
        return {"intent": intent, "planner": planner}

    async def customer(self, state):
        c = await self.call("account_summary")
        self.trace(
            "Customer",
            f"{len(c['lines'])} lines · " + ("Locked" if c["locked"] else "Account loaded"),
        )
        return {"customer": c}

    async def products(self, state):
        return {"catalog": await self.call("store_catalog")}

    async def promotions(self, state):
        result = await self.call("find_eligible_offers")
        self.trace("Promotions", ", ".join(result["offers"]) or "No active offers")
        return {"catalog": {**state["catalog"], "offers": result["offers"]}}

    async def inventory(self, state):
        stock = await self.call("check_stock")
        devices = {
            sku: {**item, "stock": stock.get(sku)} for sku, item in state["catalog"]["devices"].items()
        }
        self.trace("Inventory", f"{sum(q > 0 for q in stock.values())} models available")
        return {"catalog": {**state["catalog"], "devices": devices}}

    async def verify(self, state):
        """Check the current quote before exposing a cart or describing an alternative."""
        items = state.get("proposal") or state.get("over_budget") or state.get("suggested_cart")
        if not items:
            self.trace("Verifier", "Read-only response")
            return {"reply": state["reply"]}

        customer = state["customer"]
        plan = SalesPlan.model_validate(state["plan"])
        quote = await self.reprice(items, customer)
        if not quote:
            return {"reply": "The account or cart changed. Request a new quote.", "proposal": []}
        cap = pricing.cap_for(plan, quote["before"])
        if cap is not None and quote["monthly"] > cap:
            self.trace("Verifier", "Verified option exceeds the account budget")
            return {
                "reply": f"The verified option costs {money(quote['monthly'])}/mo for the account "
                f"and {money(quote['due'])} due today. It exceeds your monthly limit. "
                "Try a different device, a smaller data allowance, or a higher limit.",
                "proposal": [],
            }
        if state.get("suggested_cart"):
            evidence = await self.policy_evidence(["UPG-115"])
            alternative = pricing.describe(quote, state["catalog"]["plans"])
            source = " [UPG-115]" if evidence else ""
            self.trace("Verifier", "Verified an alternative device within the account budget")
            return {
                "reply": f"The requested device is unavailable in the quantity needed. "
                f"A verified alternative is {alternative}, before taxes. "
                f"Tell me which device to use before I offer a cart.{source}",
                "evidence": evidence,
                "proposal": [],
            }
        alternative = await self.reprice(state["alternative"], customer) if state.get("alternative") else None
        if alternative and cap is not None and alternative["monthly"] > cap:
            alternative = None
        self.trace("Verifier", "POS confirmed account version, eligibility, stock and pricing")
        intents = []
        for row in quote["rows"]:
            intents.append(
                {"upgrade": "DEVICE_UPGRADE", "add": "ADD_LINE", "plan": "PLAN_CHANGE"}[row["action"]]
            )
            if row["trade"] != "none":
                intents.append("TRADE_IN")
        codes = ["UPG-101"] if "DEVICE_UPGRADE" in intents else []
        codes.extend(row["offer"] for row in quote["rows"] if row["promo"] and row["offer"])
        evidence = await self.policy_evidence(codes)
        reply = pricing.verified_reply(
            quote, state["catalog"]["plans"], plan, customer, alternative,
            changed=quote["monthly"] != state.get("compared_monthly", quote["monthly"]),
        )
        if evidence:
            reply += " Policies: " + ", ".join(row["code"] for row in evidence) + "."
        return {
            "proposal": items,
            "reply": reply,
            "evidence": evidence,
            "transaction": {
                "customer_id": self.request.account,
                "intent": intents,
                "maximum_monthly_cents": cap,
                "estimated_monthly_cents": quote["monthly"],
                "due_today_cents": quote["due"],
                "currency": "USD",
                "quote_version": quote["revision"],
                "customer_version": quote["customer_version"],
                "rules": quote["rules"],
                "approval_required": True,
                "breakdown": quote["rows"],
            },
        }

    async def reprice(self, items, customer):
        result = await self.call("preview_cart", items=items)
        quote = result.get("quote")
        if not quote or quote["customer_version"] != customer["version"]:
            return None
        for item, row in zip(items, quote["rows"], strict=True):
            if any(row.get(key) != value for key, value in item.items()):
                return None
        return quote

    async def policy_evidence(self, codes):
        evidence = []
        if codes:
            result = await self.call("search_policies", question=" ".join(dict.fromkeys(codes)))
            evidence = [
                {key: row[key] for key in ("code", "title", "body")}
                for row in result["results"] if row["code"] in codes
            ]
        return evidence

    async def pricing(self, state):
        customer = state["customer"]
        if state["intent"] == "inventory":
            inventory = [
                {key: device[key] for key in ("name", "storage", "color", "stock")}
                for device in state["catalog"]["devices"].values()
                if device["stock"] is not None
            ]
            inventory.sort(key=lambda device: device["stock"] == 0)
            in_stock = sum(device["stock"] > 0 for device in inventory)
            return {
                "reply": f"{in_stock} of {len(inventory)} models in stock." if inventory else
                "No devices are listed for this store.",
                "inventory": inventory,
            }
        if customer["locked"]:
            evidence = await self.policy_evidence(["UPG-101"])
            return {"reply": "This account is locked. No change proposed. [UPG-101]", "evidence": evidence}
        previous = SalesPlan.model_validate(state["plan"]) if state.get("plan") else None
        plan = revise_plan(
            self.request.question, state["intent"], customer, state["catalog"], self.request.line, previous,
        )
        if plan.clarify == "line":
            lines = ", ".join(line["id"] for line in customer["lines"])
            reply = f"Which existing line should I change? Choose {lines}." if lines else (
                "There are no existing lines. Would you like to add a line instead?"
            )
            evidence = await self.policy_evidence(["UPG-102"]) if lines else []
            if evidence:
                reply += " [UPG-102]"
            return {"intent": "clarify", "reply": reply, "plan": plan.model_dump(), "evidence": evidence}
        if plan.clarify == "budget":
            return {
                "intent": "clarify",
                "reply": "What monthly limit should I use for the entire account?",
                "plan": plan.model_dump(),
            }
        self.trace("Plan", f"{', '.join(plan.actions)} · {plan.line or 'new line'}")
        return {**await pricing.compare_carts(state, plan, self.call, self.trace), "plan": plan.model_dump()}

    async def knowledge(self, state):
        result = await support.knowledge(state, self.request, self.call, self.trace)
        if state["intent"] == "eligibility":
            evidence = await self.policy_evidence(["UPG-101"])
            if evidence:
                result.update(reply=result["reply"] + " [UPG-101]", evidence=evidence)
        return result
