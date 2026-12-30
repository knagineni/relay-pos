"""Compare carts with the POS and render the final verified quote."""

from typing import NamedTuple

from relay.commerce.catalog import plan_name
from relay.commerce.cart import LineChange
from relay.commerce.cart_pricing import money

from .sales_plan import SalesPlan


class PricedCart(NamedTuple):
    monthly: int
    due_today: int
    items: list[dict]


def cap_for(plan, current_bill):
    cap = plan.maximum_monthly_cents
    if plan.lower_bill:
        return min(current_bill - 1, cap) if cap is not None else current_bill - 1
    return cap


def candidates(plan, catalog, current_line):
    devices = catalog["devices"]
    offers = catalog["offers"]
    eligible = sorted(
        (sku for sku, device in devices.items() if device["stock"] and
         (plan.device is None or plan.device == sku)),
        key=lambda sku: devices[sku]["price"],
    )
    multi = plan.actions == ("upgrade", "add")
    if multi and not plan.own_device:
        eligible = [sku for sku in eligible if devices[sku]["stock"] >= 2]
    if plan.actions == ("deal",):
        choices = [("plan", "own")] if not plan.device else []
        choices.extend(("upgrade", sku) for sku in eligible[:1])
    elif plan.actions == ("plan",):
        choices = [("plan", "own")]
    elif plan.actions == ("add",) and plan.own_device:
        choices = [("add", "own")]
    else:
        choices = [(plan.actions[0], sku) for sku in eligible]

    for action, sku in choices:
        for name, allowance in catalog["plans"].items():
            if allowance["gb"] < plan.minimum_gb or (plan.requested_plan and name != plan.requested_plan):
                continue
            if action == "plan" and name == current_line["plan"]:
                continue
            trade = plan.trade if action == "upgrade" else "none"
            promo = (
                (action == "add" and "PROMO-1025" in offers)
                or (trade != "none" and "PROMO-1024" in offers)
            )
            cart = [LineChange(
                action=action, line="" if action == "add" else plan.line,
                sku=sku, plan=name, trade=trade, promo=promo,
            ).model_dump()]
            if multi:
                cart.append(LineChange(
                    action="add", sku="own" if plan.own_device else sku, plan=name,
                    promo="PROMO-1025" in offers,
                ).model_dump())
            yield cart


async def compare_carts(state, plan: SalesPlan, call, trace):
    customer = state["customer"]
    catalog = state["catalog"]
    current_line = next((line for line in customer["lines"] if line["id"] == plan.line), None)
    carts = list(candidates(plan, catalog, current_line))[:9]
    capacity = 2 if plan.actions == ("upgrade", "add") and not plan.own_device else 1
    substitution = bool(
        not carts and "upgrade" in plan.actions and plan.device
        and (catalog["devices"][plan.device]["stock"] or 0) < capacity
    )
    if substitution:
        carts = list(candidates(plan.model_copy(update={"device": None}), catalog, current_line))[:9]
    trace("Pricing", f"Comparing {len(carts)} candidate carts")
    if not carts:
        return {
            "reply": "No available device and plan match those choices. "
            "Try a different device or data allowance."
        }

    priced = []
    error = ""
    for cart in carts:
        result = await call("preview_cart", items=cart)
        if "error" in result:
            error = result["error"]
        else:
            quote = result["quote"]
            priced.append(PricedCart(quote["monthly"], quote["due"], cart))
    priced.sort(key=lambda option: (option.monthly, option.due_today))
    cap = cap_for(plan, customer["bill"])
    valid = [option for option in priced if cap is None or option.monthly <= cap]

    if plan.compare_deal and plan.actions in (("plan",), ("deal",)):
        current_gb = catalog["plans"][current_line["plan"]]["gb"]
        if (
            current_gb >= plan.minimum_gb
            and plan.requested_plan in (None, current_line["plan"])
            and (cap is None or customer["bill"] <= cap)
            and all(customer["bill"] <= option.monthly for option in valid)
        ):
            return {
                "reply": f"Keep {plan_name(current_line['plan'])} ({current_gb} GB hotspot). Your current account "
                f"total of {money(customer['bill'])}/mo is already the lowest price I found."
            }
    if not valid:
        if priced:
            return {"over_budget": priced[0].items}
        return {"reply": error or "No eligible cart is available. Try a different device or plan."}

    best = valid[0]
    if substitution:
        return {"suggested_cart": best.items}
    alternative = None
    if plan.compare_deal and plan.actions == ("deal",) and best.items[0]["action"] == "plan":
        alternative = next((option.items for option in valid if option.items[0]["action"] == "upgrade"), None)
    return {"proposal": best.items, "alternative": alternative, "compared_monthly": best.monthly}


def describe(quote, plans):
    rows = " + ".join(
        f"{row['device']} on {plan_name(row['plan'])} ({plans[row['plan']]['gb']} GB hotspot)"
        for row in quote["rows"]
    )
    return f"{rows} for {money(quote['monthly'])}/mo with {money(quote['due'])} due today"


def verified_reply(quote, plans, plan, customer, alternative=None, *, changed=False):
    reply = []
    if plan.compare_deal and plan.line:
        current = next(line for line in customer["lines"] if line["id"] == plan.line)
        gb = plans[current["plan"]]["gb"]
        reply.append(f"Your account is {money(quote['before'])}/mo with {gb} GB hotspot on this line.")
        label = "The verified option is" if changed else "The lowest monthly option I found is"
        reply.append(f"{label} {describe(quote, plans)}.")
        delta = quote["before"] - quote["monthly"]
        if delta > 0:
            reply.append(f"You save {money(delta)}/mo.")
        elif delta < 0:
            reply.append(f"You pay {money(-delta)}/mo more.")
        else:
            reply.append("Your monthly bill stays the same.")
        if alternative:
            reply.append(f"For a new phone, consider {describe(alternative, plans)}.")
    else:
        reply.append(f"{describe(quote, plans)}.")
    if changed:
        reply.append("The price changed during verification. These are the latest amounts.")
    if plan.trade != "none" and any(row["trade"] != "none" for row in quote["rows"]):
        reply.append(f"Assumes a {plan.trade}-condition trade-in.")
    if any(row["installment"] or row["credit"] for row in quote["rows"]):
        reply.append(f"Equipment installments and monthly bill credits are estimated over {quote['months']} months. "
                     f"After that, service is {money(quote['after'])}/mo.")
    reply.append("Account totals exclude taxes. Review the proposed order before submission.")
    return " ".join(reply)
