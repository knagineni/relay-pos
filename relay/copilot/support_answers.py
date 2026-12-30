"""Billing, eligibility, order diagnosis and policy lookup."""

import asyncio

from relay.copilot.ollama import explain
from relay.commerce.catalog import plan_name
from relay.commerce.cart_pricing import money


async def knowledge(s, request, call, trace):
    text = request.question
    c = s["customer"]
    intent = s["intent"]
    if intent == "bill":
        details = ", ".join(f"{x['id']} · {plan_name(x['plan'])} {money(x['monthly'])}" for x in c["lines"])
        return {
            "reply": f"Current monthly bill is {money(c['bill'])} before taxes. "
            + (details or "No lines yet.")
        }
    if intent == "eligibility":
        eligible = [
            line["id"]
            for line in c["lines"]
            if line["status"] == "Active" and not line["installment"]
        ]
        return {
            "reply": "Account locked. Contact the account owner before continuing."
            if c["locked"]
            else (
                "Eligible for an equipment upgrade: " + ", ".join(eligible)
                if eligible
                else "No eligible active lines. Check installment balances and activation status."
            )
        }
    diagnosis = ""
    term = text
    if request.sale:
        order = await call("inspect_order", sale_id=request.sale)
        if "error" in order:
            return {"reply": order["error"]}
        steps = [x["kind"] for x in order["events"]]
        mappings = {
            "ACTIVATION_PENDING": ("ACT-502", "Payment recorded. Retry activation only."),
            "PROCESSING": (
                "ORD-204",
                "Execution in progress. Inspect the last completed step before resuming.",
            ),
            "PROVISION_PENDING": (
                "ACT-502",
                "eSIM timeout before capture. Retry provisioning against the existing authorization.",
            ),
            "PROVISION_FAILED": (
                "ACT-502",
                "Provisioning rejected. Authorization voided and stock released.",
            ),
            "ORDER_FAILED": (
                "ORD-203",
                "Order creation rejected. Authorization voided and stock released.",
            ),
            "REVIEW": ("ORD-202", "Gateway response uncertain. Reconcile before resubmitting."),
            "OUT_OF_STOCK": ("UPG-115", "Stock conflict before payment. Select a different phone."),
            "EXPIRED": ("ORD-204", "Quote expired. Start a new quote."),
            "AWAITING_APPROVAL": ("ORD-201", "Review the current quote with the customer."),
            "DECLINED": ("ORD-202", "Payment rejected. No charge was posted."),
            "STALE": ("ORD-201", "Account data changed. Rebuild the quote."),
        }
        last_note = order["events"][-1]["note"] if order["events"] else "No order events recorded."
        term, reason = mappings.get(order["state"], ("ORD-203", last_note))
        if "ACTIVATION_PENDING" in steps and order["state"] == "COMPLETE":
            term, reason = (
                "ACT-502",
                "An activation retry restored service. No second payment was made.",
            )
        if "PROVISION_PENDING" in steps and order["state"] == "COMPLETE":
            term, reason = (
                "ACT-502",
                "eSIM verified on retry. The original authorization was captured once.",
            )
        if "RECONCILED" in steps and order["state"] == "COMPLETE":
            term, reason = (
                "ORD-202",
                "A lost response was reconciled. The original payment is recorded.",
            )
        diagnosis = reason + " "
        trace("Support", order["state"] + " · " + str(len(steps)) + " events")
    r = await call("search_policies", question=term)
    if r["results"]:
        top = r["results"][0]
        channels = []
        if top.get("exact"):
            channels.append("Exact code")
        if top.get("keyword_rank"):
            channels.append(f"Keyword #{top['keyword_rank']}")
        if top.get("semantic_rank"):
            channels.append(f"BGE #{top['semantic_rank']}")
        trace("Retrieval", f"{top['code']} · " + " · ".join(channels))
    else:
        trace("Retrieval", "No matching policy in scope")
    evidence = [{"code": d["code"], "title": d["title"], "body": d["body"]} for d in r["results"]]
    msg = (
        evidence[0]["body"]
        if evidence
        else "No eligible policy found. Verify the policy code and store region."
    )
    if request.gemma and not diagnosis and s["planner"] == "Gemma 4" and evidence:
        try:
            async with asyncio.timeout(8):
                answer = await asyncio.to_thread(explain, r)
            if answer:
                msg = answer["answer"] + " [" + ", ".join(answer["sources"]) + "]"
                trace("Knowledge", "Gemma summary with checked source IDs")
            else:
                trace("Knowledge", "Gemma returned no cited answer. Showing the retrieved policy.")
        except (OSError, TypeError, ValueError, KeyError):
            trace("Knowledge", "Using retrieved article text")
    return {"reply": diagnosis or msg, "evidence": evidence}
