"""Store inventory, plans, promotions and service lines."""

from .rules import active as active

PLANS = {
    "Core": {"gb": 10, "price": 3500},
    "Plus": {"gb": 40, "price": 5000},
    "Ultra": {"gb": 100, "price": 6500},
}
DEVICES = {
    "air": {
        "name": "Aero 12",
        "storage": "128 GB",
        "color": "Sea glass",
        "price": 48000,
        "stock": 12,
    },
    "arc": {
        "name": "Arc Pro",
        "storage": "256 GB",
        "color": "Graphite",
        "price": 72000,
        "stock": 7,
    },
    "nova": {
        "name": "Nova Max",
        "storage": "512 GB",
        "color": "Apricot",
        "price": 96000,
        "stock": 4,
    },
    "mini": {"name": "Aero Mini", "storage": "64 GB", "color": "Lilac", "price": 36000, "stock": 0},
    "own": {"name": "Keep device", "storage": "BYOD", "color": "", "price": 0, "stock": None},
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
TRADES = {"none": 0, "good": 12000, "fair": 6000}
OPS = {"upgrade": "Device upgrade", "add": "Add a line", "plan": "Plan change"}


def line(label, plan="Plus", device="Orbit 9", installment=0):
    return {
        "id": label,
        "plan": plan,
        "device": device,
        "installment": installment,
        "monthly": PLANS[plan]["price"] + installment,
        "status": "Active",
    }


def catalog(stock):
    return {k: {**v, "stock": stock.get(k)} for k, v in DEVICES.items()}
