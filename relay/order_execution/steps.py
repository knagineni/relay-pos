"""Advance approved checkout one committed step at a time, with recovery and compensation."""

import time

from relay.providers.order_operations import invoke
from relay.commerce.catalog import line
from relay.contracts import RuleViolation, new_reference
from relay.commerce.cart import CartDraft
from relay.commerce.cart_pricing import money, price_cart
from relay.telemetry import span

NEXT_PROVIDER_STEP = {
    "AUTHORIZE": "ORDER",
    "ORDER": "PROVISION",
    "PROVISION": "VERIFY",
    "RETRY": "VERIFY",
    "VERIFY": "CAPTURE",
    "CAPTURE": "APPLY",
    "VOID": "RELEASE",
}


def transition(store, sale_id, generation, expected):
    with store.tx() as connection:
        sale = store.read_checkout_record(connection, sale_id)
        # A worker may deliver the same activity again after its transaction committed.
        if (
            sale["state"] != "PROCESSING"
            or generation != sale["generation"]
            or expected != sale["step"]
        ):
            return sale
        with span(
            "checkout." + expected,
            parent=sale.get("telemetry"),
            sale=sale_id,
            correlation=sale["correlation"],
        ):
            return CheckoutStep(store, connection, sale).run()


class CheckoutStep:
    """Apply one step and record its successor within the same ledger transaction."""

    def __init__(self, store, connection, sale):
        self.store = store
        self.connection = connection
        self.sale = sale
        self.sale_id = sale["id"]
        self.step = sale["step"]
        self.quote = sale["quote"]
        self.scenario = sale["draft"]["scenario"]

    def run(self):
        if self.step == "RESERVE":
            return self.reserve_inventory()
        if self.step == "RELEASE":
            return self.release_inventory()
        if self.step == "APPLY":
            return self.apply_account_changes()
        return self.call_provider()

    def finish(self, state, note):
        self.sale["step"] = None
        return self.store.record_checkout_state(self.connection, self.sale, state, note)

    def advance(self, step, note):
        self.sale["step"] = step
        return self.store.record_checkout_state(self.connection, self.sale, "PROCESSING", note, event=self.step)

    def release_after_failure(self, state, reason, note):
        self.sale["failure"] = {"state": state, "step": self.step, "reason": reason}
        return self.advance("RELEASE", note)

    def void_authorization(self, state, reason):
        # Void the authorization before releasing held inventory.
        self.sale["failure"] = {"state": state, "step": self.step, "reason": reason}
        return self.advance("VOID", reason)

    def reserve_inventory(self):
        if time.time() >= self.sale["expires"]:
            return self.finish("EXPIRED", "Quote expired while waiting for execution. Nothing charged.")
        customer = self.store.read_account(self.connection, self.sale["account"])
        try:
            validated = price_cart(
                customer, CartDraft(**self.sale["draft"]),
                self.store.equipment_stock(self.connection), self.quote["revision"],
            )
        except RuleViolation as error:
            return self.finish("BLOCKED", str(error))
        if validated != self.quote:
            return self.finish("STALE", "Account or price book changed before reservation.")
        if self.scenario == "stockout":
            return self.finish("OUT_OF_STOCK", "Reservation failed. Nothing charged.")

        for sku, quantity in self.quote["stock"].items():
            self.connection.execute("UPDATE stock SET qty=qty-? WHERE sku=?", (quantity, sku))
            self.connection.execute(
                "INSERT INTO inventory_reservations VALUES (?,?,?,?)",
                (self.sale_id, sku, quantity, "HELD"),
            )
        return self.advance("AUTHORIZE", "Eligibility revalidated and inventory held.")

    def release_inventory(self):
        holds = self.connection.execute(
            "SELECT sku,qty FROM inventory_reservations WHERE sale=? AND state='HELD'", (self.sale_id,),
        ).fetchall()
        for sku, quantity in holds:
            self.connection.execute("UPDATE stock SET qty=qty+? WHERE sku=?", (quantity, sku))
        self.connection.execute(
            "UPDATE inventory_reservations SET state='RELEASED' WHERE sale=?", (self.sale_id,),
        )
        self.store.append_audit_event(self.connection, self.sale_id, "RELEASE", "Released inventory without capture.")
        failure = self.sale["failure"]
        return self.finish(failure["state"], failure["reason"])

    def apply_account_changes(self):
        # CAPTURE committed the payment. Apply the line changes and attach its receipt.
        customer = self.store.read_account(self.connection, self.sale["account"])
        affected = []
        activation_pending = self.scenario == "activation"
        for item in self.quote["rows"]:
            line_id = item["line"] or new_reference("LN")
            updated = line(line_id, item["plan"], item["device"], item["installment"])
            updated.update(
                monthly=item["monthly"],
                credit=item["credit"],
                offer=item["offer"],
                status="Pending" if activation_pending else "Active",
            )
            if item["line"]:
                customer["lines"] = [
                    updated if existing["id"] == line_id else existing for existing in customer["lines"]
                ]
            else:
                customer["lines"].append(updated)
            affected.append(line_id)

        customer["version"] += 1
        self.store.save_account(self.connection, customer)
        self.connection.execute(
            "UPDATE inventory_reservations SET state='ALLOCATED' WHERE sale=?", (self.sale_id,),
        )
        self.sale["affected"] = affected
        self.sale["receipt"] = self.connection.execute(
            "SELECT receipt FROM payments WHERE sale=?", (self.sale_id,),
        ).fetchone()[0]
        self.store.append_audit_event(self.connection, self.sale_id, "ACCOUNT_UPDATED", "Account updated and receipt generated.")
        if activation_pending:
            return self.finish(
                "ACTIVATION_PENDING", "ACT-502 · Service dropped after capture. Retry activation only.",
            )
        return self.finish("COMPLETE", "Service verified. Receipt ready.")

    def call_provider(self):
        result = invoke(self.connection, self.sale, self.step)
        self.sale.setdefault("provider", {})[self.step] = result

        match self.step, result["status"]:
            case "RECONCILE", status:
                return self.reconcile_authorization(status)
            case "AUTHORIZE", "UNKNOWN":
                return self.finish("REVIEW", "Uncertain authorization. Reconcile before resubmitting.")
            case "AUTHORIZE", "DECLINED":
                return self.release_after_failure("DECLINED", "Payment declined.", "Authorization declined.")
            case "ORDER", "REJECTED":
                return self.void_authorization("ORDER_FAILED", "Order creation rejected.")
            case "PROVISION", "TIMEOUT":
                return self.finish("PROVISION_PENDING", "ACT-502 · eSIM timed out before capture.")
            case "PROVISION", "REJECTED":
                return self.void_authorization("PROVISION_FAILED", "eSIM rejected. Escalate to support.")
            case "CAPTURE", "OK":
                self.record_payment(result)
            case _, "OK":
                pass
            case _:
                raise RuleViolation("Unexpected provider status. Investigate before continuing.")

        return self.advance(
            NEXT_PROVIDER_STEP[self.step], f"{self.step.title()} succeeded · {result['ref'][:12]}",
        )

    def reconcile_authorization(self, status):
        if status != "NO_CHARGE" or self.connection.execute(
            "SELECT 1 FROM payments WHERE sale=?", (self.sale_id,),
        ).fetchone():
            return self.finish("REVIEW", "Escalate payment mismatch. Do not resubmit.")
        self.sale["failure"] = {
            "state": "VOID", "step": "AUTHORIZE", "reason": "Ledger confirmed no charge.",
        }
        return self.advance("RELEASE", "Confirmed no payment was captured.")

    def record_payment(self, result):
        receipt = "RC-" + result["ref"][:12].upper()
        amount = self.quote["due"]
        self.connection.execute("INSERT INTO payments VALUES (?,?,?)", (self.sale_id, amount, receipt))
        self.store.append_audit_event(self.connection, self.sale_id, "PAYMENT", f"Recorded demo payment of {money(amount)}")
        if self.scenario == "timeout":
            self.store.append_audit_event(self.connection, self.sale_id, "TIMEOUT", "Simulated lost capture response.")
            if invoke(self.connection, self.sale, "RECONCILE")["status"] != "CAPTURED":
                raise RuleViolation("Capture reconciliation failed.")
            self.store.append_audit_event(self.connection, self.sale_id, "RECONCILED", "Original capture found. No second payment.")


def run_local(store, sale):
    for _ in range(12):
        if sale["state"] != "PROCESSING":
            return sale
        if sale["executor"] != "local":
            raise RuleViolation("Workflow owned by Temporal.")
        sale = transition(store, sale["id"], sale["generation"], sale["step"])
    raise RuleViolation("Execution exceeded the step limit.")
