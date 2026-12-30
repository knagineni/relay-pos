"""Account-scoped queries. Cart previews never save quotes."""

from dataclasses import dataclass
from typing import Any

from relay.policies.index import Index
from relay.commerce.catalog import catalog, eligible_offers, rate_plans
from relay.contracts import RuleViolation
from relay.commerce.cart import CartDraft
from relay.commerce.cart_pricing import money
from relay.commerce.price_book import current
from relay.commerce.ledger import CommerceLedger


@dataclass(frozen=True)
class AccountTools:
    store: CommerceLedger
    index: Index
    account: str

    def account_summary(self) -> dict[str, Any]:
        """Read the selected synthetic account, current lines and recurring charges."""
        with self.store.tx(False) as con:
            customer = self.store.read_account(con, self.account)
        return {**customer, "bill": sum(a["monthly"] for a in customer["lines"])}

    def store_catalog(self) -> dict[str, Any]:
        """List available phones, stock levels, plans and valid offers."""
        with self.store.tx(False) as con:
            region = self.store.read_account(con, self.account)["region"]
            book = current()
            return {
                "plans": rate_plans(book),
                "devices": catalog(self.store.equipment_stock(con), book),
                "offers": eligible_offers(region),
            }

    def search_policies(self, question: str) -> dict[str, Any]:
        """Retrieve in-scope synthetic policies with identifiers, dates and ranking evidence."""
        with self.store.tx(False) as con:
            region = self.store.read_account(con, self.account)["region"]
        return self.index.search(question, region=region, limit=3)

    def preview_cart(self, items: list[dict]) -> dict[str, Any]:
        """Price a proposed cart on the selected account. Never creates an order."""
        try:
            return {"quote": self.store.estimate(CartDraft(account=self.account, items=items))}
        except ValueError as exc:
            return {"error": str(exc)}

    def inspect_order(self, sale_id: str) -> dict[str, Any]:
        """Inspect this customer's transaction evidence and recorded payment state."""
        with self.store.tx(False) as con:
            try:
                sale = self.store.read_checkout_record(con, sale_id)
            except RuleViolation:
                return {"error": "No matching order on this account."}
            if sale["account"] != self.account:
                return {"error": "No matching order on this account."}
            return {
                "state": sale["state"],
                "events": self.store.checkout_audit_events(con, sale_id),
                "receipt": sale["receipt"],
                "due": money(sale["quote"]["due"]),
            }

    def get_customer_profile(self) -> dict:
        """Read account identity and protection status."""
        c = self.account_summary()
        return {k: c[k] for k in ("id", "name", "region", "locked")}

    def get_authorized_lines(self) -> dict:
        """List the selected account's lines."""
        return {"lines": self.account_summary()["lines"]}

    def get_current_bill(self) -> dict:
        """Read recurring charges in cents."""
        return {"monthly": self.account_summary()["bill"]}

    def explain_charges(self) -> dict:
        """Read charges by line."""
        return {
            "lines": [
                {k: line[k] for k in ("id", "monthly", "installment", "plan")}
                for line in self.account_summary()["lines"]
            ]
        }

    def search_devices(self, query: str = "") -> dict:
        """Search the synthetic catalog by name."""
        return {
            k: v
            for k, v in self.store_catalog()["devices"].items()
            if query.lower() in v["name"].lower()
        }

    def compare_plans(self) -> dict:
        """Compare prices and allowances."""
        return self.store_catalog()["plans"]

    def find_eligible_offers(self) -> dict:
        """Return regional offers subject to final cart checks."""
        return {"offers": self.store_catalog()["offers"]}

    def check_stock(self) -> dict:
        """Return available stock after holds."""
        return {k: v["stock"] for k, v in self.search_devices().items() if v["stock"] is not None}

    def get_order_status(self, sale_id: str) -> dict:
        """Read the selected account's order status."""
        result = self.inspect_order(sale_id)
        return {k: v for k, v in result.items() if k in ("error", "state", "receipt")}

    def get_activation_status(self, sale_id: str) -> dict:
        """Read provisioning and verification evidence."""
        result = self.inspect_order(sale_id)
        if "error" in result:
            return result
        return {
            "state": result["state"],
            "steps": [
                e
                for e in result["events"]
                if e["kind"] in ("PROVISION", "RETRY", "VERIFY", "ACTIVATION_PENDING")
            ],
        }

    def investigate_transaction(self, sale_id: str) -> dict:
        """Retrieve read-only support evidence, with no remediation access."""
        return self.inspect_order(sale_id)


DOMAINS = {
    "customer": ("get_customer_profile", "get_authorized_lines"),
    "billing": ("get_current_bill", "explain_charges"),
    "product": ("search_devices", "compare_plans", "preview_cart"),
    "promotion": ("find_eligible_offers",),
    "inventory": ("check_stock",),
    "order": ("get_order_status",),
    "provisioning": ("get_activation_status",),
    "knowledge": ("search_policies",),
    "support": ("investigate_transaction",),
}
