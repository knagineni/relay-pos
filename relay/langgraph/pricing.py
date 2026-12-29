"""Build and compare candidate carts within the customer's constraints."""

import re

from relay.pos.models import Item
from relay.pos.pricing import money

from .routing import deal_intent


def preference(text, devices):
    t = text.lower()
    gb = re.search(r"(\d+)\s*gb\b", t)
    budget = re.search(
        r"(?:below|under|at most|no more than|budget(?: of)?|maximum|up to|less than)\s*\$?([0-9]+(?:\.[0-9]{1,2})?)",
        t,
    )
    cap = round(float(budget[1]) * 100) if budget else None
    if budget and budget[0].startswith(("below", "under", "less")):
        cap -= 1
    sku = next((k for k, d in devices.items() if d["name"].lower() in t), None)
    return (int(gb[1]) if gb else 0), cap, sku


async def compare_carts(s, request, call, trace):
    text = request.question
    c = s["customer"]
    catalog = s["catalog"]
    dev = catalog["devices"]
    action = s["intent"]
    if action == "inventory":
        return {
            "reply": " • ".join(
                d["name"] + " — " + str(d["stock"]) + " available"
                for d in dev.values()
                if d["stock"] is not None
            )
        }
    if c["locked"]:
        return {"reply": "This account is locked. No change proposed."}
    cur = next((line for line in c["lines"] if line["id"] == request.line), None)
    if len(re.findall(r"\badd\b", text, re.IGNORECASE)) and re.search(
        "upgrade", text, re.IGNORECASE
    ):
        action = "add"
    if action != "add" and not cur:
        return {"reply": "Select a line first or ask to add a new line."}
    minimum, cap, sku = preference(text, dev)
    if re.search(r"lower|reduce|cheaper|less than my|save", text, re.IGNORECASE):
        cap = min(cap if cap is not None else c["bill"], c["bill"] - 1)
    own = action == "plan" or re.search(r"byod|own (phone|device)", text, re.IGNORECASE)
    choices = [k for k, v in dev.items() if v["stock"] and (not sku or sku == k)]
    if action == "deal" and sku:
        action = "upgrade"
    if action != "deal" and not own and not choices:
        return {"reply": "That phone is out of stock. Select a different model."}
    multi = action == "add" and "upgrade" in text.lower()
    wants_trade = bool(re.search(r"trade[ -]?in", text, re.IGNORECASE))
    if multi and not cur:
        return {"reply": "Select the existing line to upgrade first."}
    if multi and not choices:
        return {"reply": "No upgrade device is available."}
    eligible = sorted(choices, key=lambda k: dev[k]["price"])
    if multi and not own:
        eligible = [k for k in eligible if dev[k]["stock"] >= 2]
        if not eligible:
            return {
                "reply": "Two matching devices are unavailable. Try bringing your own phone for the new line."
            }
    trace("Selection", f"{len(eligible)} models meet stock constraints")
    trade = (
        "good" if action == "upgrade" and re.search("trade[ -]?in", text, re.IGNORECASE) else "none"
    )
    promo = (action == "add" and "PROMO-1025" in catalog["offers"]) or (
        trade != "none" and "PROMO-1024" in catalog["offers"]
    )
    options = []
    models = ["own"] if own and not multi else eligible
    if action == "deal":
        # Device installments increase with retail price. Compare the lowest
        # in-stock price on each plan against keeping the current phone.
        models = ["own", *eligible[:1]]
    for model in models:
        change = action
        if action == "deal":
            change = "plan" if model == "own" else "upgrade"
        for name, plan in catalog["plans"].items():
            if plan["gb"] < minimum or (change == "plan" and name == cur["plan"]):
                continue
            rows = [
                Item(
                    action=change,
                    line="" if action == "add" else cur["id"],
                    sku="own" if own else model,
                    plan=name,
                    trade=trade,
                    promo=promo,
                ).model_dump()
            ]
            if multi:
                rows.insert(
                    0,
                    Item(
                        action="upgrade",
                        line=cur["id"],
                        sku=model,
                        plan=name,
                        trade="good" if wants_trade else "none",
                        promo=wants_trade and "PROMO-1024" in catalog["offers"],
                    ).model_dump(),
                )
            options.append(rows)
    options = options[:9]
    trace("Pricing", f"Comparing {len(options)} candidate carts")
    valid = []
    error = ""
    for items in options:
        result = await call("preview_cart", items=items)
        if "error" in result:
            error = result["error"]
            continue
        quote = result["quote"]
        if cap is None or quote["monthly"] <= cap:
            valid.append((quote["monthly"], items, quote["due"]))
    is_deal = deal_intent(text) and action in ("plan", "deal", "upgrade")
    plans = catalog["plans"]
    if is_deal and action != "upgrade":
        current_gb = plans[cur["plan"]]["gb"]
        if (
            current_gb >= minimum
            and (cap is None or c["bill"] <= cap)
            and all(c["bill"] <= row[0] for row in valid)
        ):
            return {
                "reply": f"Keep {cur['plan']} ({current_gb} GB). Your current account "
                f"total of {money(c['bill'])}/mo is already the lowest price I found."
            }
    if not valid:
        return {
            "reply": error
            or "No eligible cart meets those constraints. Try a higher monthly limit or a smaller data allowance."
        }
    cost, items, due = min(valid, key=lambda x: (x[0], x[2]))
    if is_deal:
        current_gb = plans[cur["plan"]]["gb"]

        def describe(row):
            monthly, cart, upfront = row
            item = cart[0]
            model = dev[item["sku"]]["name"] if item["sku"] != "own" else cur["device"]
            gb = plans[item["plan"]]["gb"]
            return (f"{model} on {item['plan']} ({gb} GB) for {money(monthly)}/mo "
                    f"with {money(upfront)} due today")

        delta = c["bill"] - cost
        comparison = "Your monthly bill stays the same."
        if delta > 0:
            comparison = f"You save {money(delta)}/mo."
        elif delta < 0:
            comparison = f"You pay {money(-delta)}/mo more."
        reply = [
            f"Your account is {money(c['bill'])}/mo with {current_gb} GB on this line.",
            f"The lowest monthly option is {describe((cost, items, due))}.",
            comparison,
        ]
        if action == "deal" and items[0]["action"] == "plan":
            upgrades = [row for row in valid if row[1][0]["action"] == "upgrade"]
            if upgrades:
                reply.append(f"For a new phone, consider {describe(min(upgrades, key=lambda row: row[0]))}.")
        if trade != "none":
            reply.append("Assumes a good-condition trade-in.")
        reply.append("Account totals are before taxes. Review the proposed cart before checkout.")
        return {"reply": " ".join(reply), "proposal": items}
    desc = " + ".join(i["plan"] + " · " + dev[i["sku"]]["name"] for i in items)
    return {
        "reply": f"{desc}. Account total {money(cost)}/mo and {money(due)} due today before taxes. "
        + (
            "Assumes a good-condition trade-in. "
            if any(i["trade"] != "none" for i in items)
            else ""
        )
        + "Review the proposed cart before checkout.",
        "proposal": items,
    }
