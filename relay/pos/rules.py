"""Synthetic effective-dated price books. Amounts are integer cents."""

import os
from dataclasses import dataclass
from datetime import date


@dataclass(frozen=True)
class PriceBook:
    version: str
    line_fee: int
    monthly_promotion: int
    starts: str = "2026-01-01"
    ends: str = "2028-12-31"
    months: int = 24

    def eligible(self, code, region, today=None):
        day = today or date.today().isoformat()
        return self.starts <= day <= self.ends and (
            code == "PROMO-1024" or (code == "PROMO-1025" and region == "WEST")
        )


BOOKS = {
    "retail-v1": PriceBook("retail-v1", 2000, 500),
    "retail-v2": PriceBook("retail-v2", 2500, 600),
}


def current():
    return BOOKS[os.getenv("RELAY_PRICE_BOOK", "retail-v1")]


def active(code, region, today=None):
    return current().eligible(code, region, today)
