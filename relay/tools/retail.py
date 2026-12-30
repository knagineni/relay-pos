"""Account-scoped queries. Cart previews never save quotes."""

from dataclasses import dataclass
from typing import Any

from relay.knowledge.index import Index
from relay.pos.catalog import PLANS, active, catalog
from relay.pos.models import Draft, Invalid
from relay.pos.pricing import money
from relay.pos.store import Store


@dataclass(frozen=True)
class RetailTools:
    store: Store
    index: Index
    account: str

    def account_summary(self) -> dict[str, Any]:
        """Read the selected synthetic account, current lines and recurring charges."""
        with self.store.tx(False) as con:
            customer = self.store.customer(con, self.account)
        return {**customer, "bill": sum(a["monthly"] for a in customer["lines"])}

    def store_catalog(self) -> dict[str, Any]:
        """List available phones, stock levels, plans and valid offers."""
        with self.store.tx(False) as con:
            region = self.store.customer(con, self.account)["region"]
            return {
                "plans": PLANS,
                "devices": catalog(self.store.stock(con)),
                "offers": [c for c in ("PROMO-1024", "PROMO-1025") if active(c, region)],
            }

    def search_policies(self, question: str) -> dict[str, Any]:
        """Retrieve in-scope synthetic policies with identifiers, dates and ranking evidence."""
        with self.store.tx(False) as con:
            region = self.store.customer(con, self.account)["region"]
        return self.index.search(question, region=region, limit=3)

    def preview_cart(self, items: list[dict]) -> dict[str, Any]:
        """Price a proposed cart on the selected account. Never creates an order."""
        try:
            return {"quote": self.store.estimate(Draft(account=self.account, items=items))}
        except (Invalid, ValueError) as exc:
            return {"error": str(exc)}

    def inspect_order(self, sale_id: str) -> dict[str, Any]:
        """Inspect this customer's transaction evidence and recorded payment state."""
        with self.store.tx(False) as con:
            try:
                sale = self.store.get(con, sale_id)
            except Invalid:
                return {"error": "No matching order on this account."}
            if sale["account"] != self.account:
                return {"error": "No matching order on this account."}
            return {
                "state": sale["state"],
                "events": self.store.audit(con, sale_id),
                "receipt": sale["receipt"],
                "due": money(sale["quote"]["due"]),
            }
