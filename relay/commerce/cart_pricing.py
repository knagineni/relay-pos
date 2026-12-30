"""Validate line changes and calculate whole-account quote totals in cents."""

from .catalog import DEVICES, active
from relay.contracts import RuleViolation
from .price_book import current

def money(cents):
    return f"${cents / 100:,.{2 if cents % 100 else 0}f}"


def validate_line_change(item, previous_line, changed_lines):
    if item.action == "add" and item.line:
        raise RuleViolation("A new line of service needs its own line.")
    if item.action != "add" and (not previous_line or item.line in changed_lines):
        raise RuleViolation("Select one distinct account line per change.")
    if previous_line:
        if previous_line["status"] != "Active":
            raise RuleViolation("Complete service activation before making another change.")
        if item.action == "upgrade" and previous_line["installment"]:
            raise RuleViolation("This line has an installment balance. Select a rate plan change or another line.")
    if item.action == "plan" and (item.sku != "own" or previous_line["plan"] == item.plan):
        raise RuleViolation("For a rate plan change, keep the existing equipment and select a different plan.")
    if item.action == "upgrade" and item.sku == "own":
        raise RuleViolation("Select new equipment for this upgrade.")
    if item.trade != "none" and item.action != "upgrade":
        raise RuleViolation("Trade-in applies to equipment upgrades on an existing line.")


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
        raise RuleViolation("Offer unavailable. Check region, dates and trade-in eligibility.")
    return code


def price_line(item, previous_line, region, book, price_adjustment):
    offer = promotion_for(item, region)
    device = DEVICES[item.sku]
    installment = device["installment"]
    retail = installment * book.months
    credit = book.trade_credits[item.trade] + (book.monthly_promotion if offer else 0)
    if item.action == "plan":
        # A plan change carries forward the existing financing and credits.
        installment = previous_line["installment"]
        credit = previous_line.get("credit", 0)
        offer = previous_line.get("offer")
    if item.sku == "own":
        device_name = previous_line["device"] if previous_line else "Customer device"
    else:
        device_name = device["name"]

    service = book.plan_rates[item.plan] + price_adjustment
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


def price_cart(customer, draft, stock, revision=1):
    if customer["id"] != draft.account or customer["locked"]:
        raise RuleViolation("Wireless account lock is active. Ask the account owner to review UPG-101.")

    book = current()
    existing_lines = {line["id"]: line for line in customer["lines"]}
    added_lines = sum(item.action == "add" for item in draft.items)
    if len(existing_lines) + added_lines > 6:
        raise RuleViolation("The demo allows a maximum of six lines.")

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
                raise RuleViolation(f"{DEVICES[item.sku]['name']} is out of stock. Choose another device.")
            required_stock[item.sku] = quantity
        price_adjustment = book.revision_increase if revision > 1 and not rows else 0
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
        + sum(
            line["monthly"] - line["installment"] + line.get("credit", 0)
            for line in unchanged_lines
        ),
        "revision": revision,
        "rules": book.version,
        "line_fee": book.line_fee,
        "months": book.months,
        "customer_version": customer["version"],
    }
