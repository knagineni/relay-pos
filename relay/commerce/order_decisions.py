"""Commit checkout decisions and choose how an interrupted sale should resume."""

import time

from relay.telemetry import carrier

from relay.contracts import RuleViolation, new_reference
from .cart import CartDraft
from .cart_pricing import money, price_cart
from .quotes import QUOTE_LIFETIME, has_unresolved_order

RESUME_AFTER = 60
PROVIDER_RECOVERY_STEPS = {"PROVISION_PENDING": "RETRY", "REVIEW": "RECONCILE"}


def record_approval(connection, sale_id, revision, actor, verification, decision):
    connection.execute(
        "INSERT INTO approvals VALUES (?,?,?,?,?,?)",
        (sale_id, revision, actor, verification, decision, time.time()),
    )


def begin_checkout(store, connection, sale, revision, decision, actor, verification, executor):
    quote = sale["quote"]
    if quote["revision"] != revision:
        raise RuleViolation("This quote changed. Review the latest price.")
    account = sale["account"]
    if verification:
        store.validate_verification(connection, actor, account, verification)
    if sale["state"] != "AWAITING_APPROVAL":
        return sale

    sale_id = sale["id"]
    if decision == "decline":
        record_approval(connection, sale_id, revision, actor, verification, decision)
        return store.record_checkout_state(connection, sale, "CANCELLED", "Approval declined. Nothing charged.")
    if decision != "approve":
        raise RuleViolation("Explicit approval is required.")
    if time.time() >= sale["expires"]:
        return store.record_checkout_state(
            connection, sale, "EXPIRED", "Quote expired. Recalculate before proceeding."
        )

    customer = store.read_account(connection, account)
    if customer["version"] != quote["customer_version"] or has_unresolved_order(connection, account):
        return store.record_checkout_state(connection, sale, "STALE", "Account changed or an order needs review.")

    draft = CartDraft(**sale["draft"])
    stock = store.equipment_stock(connection)
    try:
        current_quote = price_cart(customer, draft, stock, revision)
    except RuleViolation as error:
        return store.record_checkout_state(connection, sale, "BLOCKED", str(error))

    if draft.scenario == "changed" and revision == 1:
        # The price-change scenario requires consent for a second revision.
        current_quote = price_cart(customer, draft, stock, 2)
    if quote != current_quote:
        if current_quote["revision"] == revision:
            return store.record_checkout_state(connection, sale, "STALE", "Catalog changed. Start a fresh quote.")
        before = money(quote["monthly"])
        after = money(current_quote["monthly"])
        sale.update(quote=current_quote, expires=time.time() + QUOTE_LIFETIME)
        return store.record_checkout_state(
            connection, sale, "AWAITING_APPROVAL",
            f"Monthly bill changed from {before} to {after}. Review quote v2."
        )

    record_approval(connection, sale_id, revision, actor, verification, decision)
    sale.update(telemetry=carrier(), executor=executor, approved_by=actor, step="RESERVE")
    sale.setdefault("correlation", new_reference("TX"))
    start_generation(sale, 1)
    store.append_audit_event(
        connection, sale_id, "CONSENT", f"{actor} approved simulated quote v{revision} · {quote['rules']}"
    )
    return store.record_checkout_state(connection, sale, "PROCESSING", "Approved. Ready for inventory reservation.")


def start_generation(sale, generation):
    # Workers reject activities from earlier generations.
    sale["generation"] = generation
    sale["workflow"] = f"{sale['correlation']}-{generation}"


def begin_recovery(store, connection, sale, actor, executor):
    sale_id = sale["id"]
    state = sale["state"]
    if (state == "PROCESSING" or state in PROVIDER_RECOVERY_STEPS) and (
        sale.get("executor", executor) != executor
    ):
        raise RuleViolation("Resume on the original transaction engine.")

    if state == "PROCESSING":
        updated_at = connection.execute("SELECT ts FROM sales WHERE id=?", (sale_id,)).fetchone()[0]
        if time.time() - updated_at < RESUME_AFTER:
            raise RuleViolation("The workflow is active. Resume after 60 seconds without progress.")
        start_generation(sale, sale["generation"] + 1)
        return store.record_checkout_state(connection, sale, "PROCESSING", f"{actor} resumed {sale['step']}.")

    if state in PROVIDER_RECOVERY_STEPS:
        if not sale.get("provider"):
            if connection.execute("SELECT receipt FROM payments WHERE sale=?", (sale_id,)).fetchone():
                raise RuleViolation("Payment exists. Escalate for manual reconciliation.")
            return store.record_checkout_state(connection, sale, "VOID", "Legacy ledger confirmed no charge.")
        sale["step"] = PROVIDER_RECOVERY_STEPS[state]
        start_generation(sale, sale["generation"] + 1)
        return store.record_checkout_state(
            connection, sale, "PROCESSING", f"{actor} requested {sale['step'].lower()}."
        )

    if state == "ACTIVATION_PENDING":
        # Capture and account updates already committed. Only retry activation.
        store.append_audit_event(connection, sale_id, "RECOVERY", f"{actor} requested activation retry.")
        customer = store.read_account(connection, sale["account"])
        for line in customer["lines"]:
            if line["id"] in sale["affected"]:
                line["status"] = "Active"
        customer["version"] += 1
        store.save_account(connection, customer)
        return store.record_checkout_state(
            connection, sale, "COMPLETE",
            "Retried activation only. Verified service without another payment.",
        )
    return sale
