"""Calculate a quote without changing stock or recording a payment."""

from .catalog import DEVICES, PLANS, TRADES, active
from .models import Invalid
from .rules import current


def money(cents):
    return f"${cents / 100:,.2f}"


def price(customer, draft, stock, revision=1):
    if customer["id"] != draft.account or customer["locked"]:
        raise Invalid("Account locked. Ask the account owner to review UPG-101.")
    book = current()
    old = {a["id"]: a for a in customer["lines"]}
    if len(old) + sum(x.action == "add" for x in draft.items) > 6:
        raise Invalid("The demo allows a maximum of six lines.")
    touched = set()
    need = {}
    rows = []
    for x in draft.items:
        adding = x.action == "add"
        prior = old.get(x.line)
        if adding and x.line:
            raise Invalid("Add a line must not replace an existing line.")
        if not adding and (not prior or x.line in touched):
            raise Invalid("Select one distinct account line per change.")
        if prior:
            touched.add(x.line)
            if prior["status"] != "Active":
                raise Invalid("Resolve pending activation before another change.")
            if x.action == "upgrade" and prior["installment"]:
                raise Invalid(
                    "This line has active financing. Choose a plan change or a different line."
                )
        if x.action == "plan" and (x.sku != "own" or prior["plan"] == x.plan):
            raise Invalid("Plan changes must keep the device and select a different plan.")
        if x.action == "upgrade" and x.sku == "own":
            raise Invalid("Select a replacement phone for the upgrade.")
        if x.trade != "none" and x.action != "upgrade":
            raise Invalid("Trade-in requires an existing line upgrade.")
        if x.sku != "own":
            need[x.sku] = need.get(x.sku, 0) + 1
            if need[x.sku] > stock.get(x.sku, 0):
                raise Invalid(f"{DEVICES[x.sku]['name']} is out of stock. Choose another device.")
        code = None
        if x.promo:
            if x.action == "upgrade" and x.trade != "none":
                code = "PROMO-1024"
            elif adding:
                code = "PROMO-1025"
            if not code or not active(code, customer["region"]):
                raise Invalid("Offer unavailable. Check region, dates and trade-in eligibility.")
        retail = DEVICES[x.sku]["price"]
        installment = retail // book.months if x.action != "plan" else prior["installment"]
        credit = TRADES[x.trade] // book.months + (book.monthly_promotion if code else 0)
        if x.action == "plan":
            credit = prior.get("credit", 0)
            code = prior.get("offer")
        service = PLANS[x.plan]["price"] + (500 if revision > 1 and not rows else 0)
        name = (
            DEVICES[x.sku]["name"]
            if x.sku != "own"
            else (prior["device"] if prior else "Customer device")
        )
        rows.append(
            {
                **x.model_dump(),
                "offer": code,
                "device": name,
                "service": service,
                "installment": installment,
                "credit": credit,
                "monthly": service + installment - credit,
                "original": prior["monthly"] if prior else 0,
                "retail": retail,
            }
        )
    unchanged = sum(a["monthly"] for a in old.values() if a["id"] not in touched)
    total = unchanged + sum(a["monthly"] for a in rows)
    return {
        "rows": rows,
        "stock": need,
        "unchanged": unchanged,
        "monthly": total,
        "before": sum(a["monthly"] for a in old.values()),
        "due": sum(book.line_fee for a in rows if a["action"] != "plan"),
        "after": sum(a["service"] for a in rows)
        + sum(PLANS[a["plan"]]["price"] for a in old.values() if a["id"] not in touched),
        "revision": revision,
        "rules": book.version,
        "line_fee": book.line_fee,
        "months": book.months,
        "customer_version": customer["version"],
    }
