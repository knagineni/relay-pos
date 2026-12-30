"""Validate line changes and calculate whole-account quote totals in cents."""

from .catalog import DEVICES, PLANS, TRADES, active
from .models import Invalid
from .rules import current

PRICE_CHANGE_CENTS = 500


def money(cents):
    return f"${cents / 100:,.2f}"


def validate_line_change(item, previous_line, changed_lines):
    if item.action == "add" and item.line:
        raise Invalid("Add a line must not replace an existing line.")
    if item.action != "add" and (not previous_line or item.line in changed_lines):
        raise Invalid("Select one distinct account line per change.")
    if previous_line:
        if previous_line["status"] != "Active":
            raise Invalid("Resolve pending activation before another change.")
        if item.action == "upgrade" and previous_line["installment"]:
            raise Invalid("This line has active financing. Choose a plan change or a different line.")
    if item.action == "plan" and (item.sku != "own" or previous_line["plan"] == item.plan):
        raise Invalid("Plan changes must keep the device and select a different plan.")
    if item.action == "upgrade" and item.sku == "own":
        raise Invalid("Select a replacement phone for the upgrade.")
    if item.trade != "none" and item.action != "upgrade":
        raise Invalid("Trade-in requires an existing line upgrade.")


def promotion_for(item, region):
    if not item.promo:
        return None

    if item.action == "upgrade" and item.trade != "none":
        code = "PROMO-1024"
    elif item.action == "add":
        code = "PROMO-1025"
    else:
        code = None
    if not code or not active(code, region):
        raise Invalid("Offer unavailable. Check region, dates and trade-in eligibility.")
    return code


def price_line(item, previous_line, region, book, price_adjustment):
    offer = promotion_for(item, region)
    device = DEVICES[item.sku]
    retail = device["price"]
    installment = retail // book.months
    credit = TRADES[item.trade] // book.months + (book.monthly_promotion if offer else 0)
    if item.action == "plan":
        # A plan change carries forward the existing financing and credits.
        installment = previous_line["installment"]
        credit = previous_line.get("credit", 0)
        offer = previous_line.get("offer")
    if item.sku == "own":
        device_name = previous_line["device"] if previous_line else "Customer device"
    else:
        device_name = device["name"]

    service = PLANS[item.plan]["price"] + price_adjustment
    return {
        **item.model_dump(),
        "offer": offer,
        "device": device_name,
        "service": service,
        "installment": installment,
        "credit": credit,
        "monthly": service + installment - credit,
        "original": previous_line["monthly"] if previous_line else 0,
        "retail": retail,
    }


def price(customer, draft, stock, revision=1):
    if customer["id"] != draft.account or customer["locked"]:
        raise Invalid("Account locked. Ask the account owner to review UPG-101.")

    book = current()
    existing_lines = {line["id"]: line for line in customer["lines"]}
    added_lines = sum(item.action == "add" for item in draft.items)
    if len(existing_lines) + added_lines > 6:
        raise Invalid("The demo allows a maximum of six lines.")

    changed_lines = set()
    required_stock = {}
    rows = []
    for item in draft.items:
        previous_line = existing_lines.get(item.line)
        validate_line_change(item, previous_line, changed_lines)
        if previous_line:
            changed_lines.add(item.line)
        if item.sku != "own":
            quantity = required_stock.get(item.sku, 0) + 1
            if quantity > stock.get(item.sku, 0):
                raise Invalid(f"{DEVICES[item.sku]['name']} is out of stock. Choose another device.")
            required_stock[item.sku] = quantity
        price_adjustment = PRICE_CHANGE_CENTS if revision > 1 and not rows else 0
        rows.append(price_line(item, previous_line, customer["region"], book, price_adjustment))

    unchanged_lines = [line for line_id, line in existing_lines.items() if line_id not in changed_lines]
    unchanged_monthly = sum(line["monthly"] for line in unchanged_lines)
    return {
        "rows": rows,
        "stock": required_stock,
        "unchanged": unchanged_monthly,
        "monthly": unchanged_monthly + sum(row["monthly"] for row in rows),
        "before": sum(line["monthly"] for line in existing_lines.values()),
        "due": sum(book.line_fee for row in rows if row["action"] != "plan"),
        "after": sum(row["service"] for row in rows)
        + sum(PLANS[line["plan"]]["price"] for line in unchanged_lines),
        "revision": revision,
        "rules": book.version,
        "line_fee": book.line_fee,
        "months": book.months,
        "customer_version": customer["version"],
    }
