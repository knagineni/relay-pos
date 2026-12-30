"""Store inventory, plans, promotions and service lines."""

import json

from .price_book import active, current

PLANS = {
    "Core": {"name": "Unlimited Value", "gb": 10},
    "Plus": {"name": "Unlimited Extra", "gb": 50},
    "Ultra": {"name": "Unlimited Premium", "gb": 100},
}
DEVICES = {
    "air": {
        "name": "Google Pixel 9",
        "storage": "128 GB",
        "color": "Porcelain",
        "installment": 2000,
        "stock": 12,
    },
    "arc": {
        "name": "iPhone 16",
        "storage": "256 GB",
        "color": "Black",
        "installment": 3000,
        "stock": 7,
    },
    "nova": {
        "name": "Samsung Galaxy S24 Ultra",
        "storage": "512 GB",
        "color": "Titanium Gray",
        "installment": 4000,
        "stock": 4,
    },
    "mini": {"name": "iPhone 13 mini", "storage": "128 GB", "color": "Pink", "installment": 1500, "stock": 0},
    "own": {"name": "Bring your own device", "storage": "BYOD", "color": "", "installment": 0, "stock": None},
}
# Stock, draft and reservation records keep their existing SKU keys.
LEGACY_MODELS = {
    "Aero 12": DEVICES["air"]["name"],
    "Arc Pro": DEVICES["arc"]["name"],
    "Nova Max": DEVICES["nova"]["name"],
    "Aero Mini": DEVICES["mini"]["name"],
    "Orbit 9": "iPhone 12",
    "Aero 10": "Google Pixel 7",
}

SCENARIOS = {
    "normal": "Standard sale",
    "changed": "Price changes",
    "timeout": "Lost receipt",
    "decline": "Payment declined",
    "activation": "Activation fails",
    "unknown": "Uncertain order",
    "order": "Order rejected",
    "provision": "eSIM timeout before capture",
    "reject": "eSIM rejected",
    "stockout": "Stock lost at checkout",
}
OPS = {"upgrade": "Equipment upgrade", "add": "Add a line of service", "plan": "Rate plan change"}


def plan_name(plan):
    return PLANS[plan]["name"]


def rate_plans(book):
    return {key: {**plan, "price": book.plan_rates[key]} for key, plan in PLANS.items()}


def line(label, plan="Plus", device="iPhone 12", installment=0):
    return {
        "id": label,
        "plan": plan,
        "device": device,
        "installment": installment,
        "monthly": current().plan_rates[plan] + installment,
        "status": "Active",
    }


def catalog(stock, book):
    return {
        sku: {**device, "price": device["installment"] * book.months, "stock": stock.get(sku)}
        for sku, device in DEVICES.items()
    }


def eligible_offers(region):
    return [code for code in ("PROMO-1024", "PROMO-1025") if active(code, region)]


def read_record(detail):
    """Resolve renamed devices in persisted quotes, account lines and Copilot runs."""
    def update_names(record):
        if "device" in record:
            record["device"] = LEGACY_MODELS.get(record["device"], record["device"])
        if record.get("inventory"):
            for device in record["inventory"]:
                device["name"] = LEGACY_MODELS.get(device["name"], device["name"])
        if record.get("reply"):
            for old_name, new_name in LEGACY_MODELS.items():
                record["reply"] = record["reply"].replace(old_name, new_name)
        return record

    return json.loads(detail, object_hook=update_names)
