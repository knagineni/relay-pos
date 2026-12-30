"""Synthetic effective-dated price books. Amounts are integer cents."""

import os
from dataclasses import dataclass, replace
from datetime import date


@dataclass(frozen=True)
class PriceBook:
    version: str
    line_fee: int
    monthly_promotion: int
    months: int
    plan_rates: dict[str, int]
    trade_credits: dict[str, int]
    revision_increase: int
    starts: str = "2026-01-01"
    ends: str = "2028-12-31"

    def eligible(self, code, region, today=None):
        day = today or date.today().isoformat()
        return self.starts <= day <= self.ends and (
            code == "PROMO-1024" or (code == "PROMO-1025" and region == "WEST")
        )


LEGACY_BOOK = PriceBook(
    "retail-v1", line_fee=2000, monthly_promotion=500, months=24,
    plan_rates={"Core": 3500, "Plus": 5000, "Ultra": 6500},
    trade_credits={"none": 0, "good": 500, "fair": 250},
    revision_increase=500,
)
DEMO_BOOK = PriceBook(
    "retail-v3", line_fee=3000, monthly_promotion=1000, months=36,
    plan_rates={"Core": 4000, "Plus": 6000, "Ultra": 8000},
    trade_credits={"none": 0, "good": 1000, "fair": 500},
    revision_increase=1000,
)
BOOKS = {
    LEGACY_BOOK.version: LEGACY_BOOK,
    "retail-v2": replace(LEGACY_BOOK, version="retail-v2", line_fee=2500, monthly_promotion=600),
    DEMO_BOOK.version: DEMO_BOOK,
}


def current():
    return BOOKS[os.getenv("RELAY_PRICE_BOOK", DEMO_BOOK.version)]


def active(code, region, today=None):
    return current().eligible(code, region, today)
