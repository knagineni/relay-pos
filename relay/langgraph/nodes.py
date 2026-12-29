"""Request-scoped graph nodes shared by both execution modes."""

import asyncio
from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol

from relay.gemma import MODEL, gemma_intent

from . import pricing, support
from .routing import asks_for_policy, classify, deal_intent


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


    async def supervise(self, s):
        intent = classify(self.request.question)
        planner = "Rules"
        if not self.request.sale and intent in ("model", "followup"):
            answer = self.explain_routing(intent)
            self.trace("Supervisor", planner + " → " + answer["intent"])
            return {**answer, "planner": planner}
        if self.request.gemma:
            try:
                intent = await asyncio.to_thread(gemma_intent, self.request.question)
                planner = "Gemma 4"
            except (OSError, ValueError, TypeError, KeyError):
                planner = "Rules · Gemma unavailable"
        if self.request.sale:
            intent = "support"
        elif asks_for_policy(self.request.question):
            if intent != "policy":
                self.trace("Routing", f"Policy lookup takes precedence over {intent}")
            intent = "policy"
        elif deal := deal_intent(self.request.question):
            if intent != deal:
                self.trace("Routing", f"Deal comparison takes precedence over {intent}")
            intent = deal
        self.trace("Supervisor", planner + " → " + intent)
        return {"intent": intent, "planner": planner}

    async def customer(self, s):
        c = await self.call("account_summary")
        self.trace(
            "Customer",
            f"{len(c['lines'])} lines · " + ("Locked" if c["locked"] else "Account loaded"),
        )
        return {"customer": c}

    async def products(self, s):
        return {"catalog": await self.call("store_catalog")}

    async def promotions(self, s):
        result = await self.call("find_eligible_offers")
        self.trace("Promotions", ", ".join(result["offers"]) or "No active offers")
        return {"catalog": {**s["catalog"], "offers": result["offers"]}}

    async def inventory(self, s):
        stock = await self.call("check_stock")
        devices = {
            sku: {**item, "stock": stock.get(sku)} for sku, item in s["catalog"]["devices"].items()
        }
        self.trace("Inventory", f"{sum(q > 0 for q in stock.values())} models available")
        return {"catalog": {**s["catalog"], "devices": devices}}

    async def verify(self, s):
        if s.get("proposal"):
            result = await self.call("preview_cart", items=s["proposal"])
            if "error" in result:
                return {"reply": "The cart changed. Request a new quote.", "proposal": []}
            self.trace("Verifier", "Repriced in the POS. No order placed.")
            from .pricing import preference

            q = result["quote"]
            _, cap, _ = preference(self.request.question, s["catalog"]["devices"])
            if cap is not None and q["monthly"] > cap:
                return {
                    "reply": "Pricing changed beyond your budget. Request another quote.",
                    "proposal": [],
                }
            intents = []
            for row in q["rows"]:
                intents.append(
                    {"upgrade": "DEVICE_UPGRADE", "add": "ADD_LINE", "plan": "PLAN_CHANGE"}[
                        row["action"]
                    ]
                )
                if row["trade"] != "none":
                    intents.append("TRADE_IN")
            return {
                "reply": s["reply"],
                "transaction": {
                    "customer_id": self.request.account,
                    "intent": intents,
                    "maximum_monthly_cents": cap,
                    "estimated_monthly_cents": q["monthly"],
                    "due_today_cents": q["due"],
                    "currency": "USD",
                    "quote_version": q["revision"],
                    "rules": q["rules"],
                    "approval_required": True,
                    "breakdown": q["rows"],
                },
            }
        else:
            self.trace("Verifier", "Read-only response")
        return {"reply": s["reply"]}

    async def pricing(self, s):
        return await pricing.compare_carts(s, self.request, self.call, self.trace)

    async def knowledge(self, s):
        return await support.knowledge(s, self.request, self.call, self.trace)
