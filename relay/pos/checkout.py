"""Commit checkout decisions and choose how an interrupted sale should resume."""

import time

from relay.telemetry import carrier

from .models import Draft, Invalid, new_reference
from .pricing import price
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
        raise Invalid("This quote changed. Review the latest price.")
    if sale["state"] != "AWAITING_APPROVAL":
        return sale

    sale_id = sale["id"]
    account = sale["account"]
    if verification:
        store.validate_verification(connection, actor, account, verification)
    if decision == "decline":
        record_approval(connection, sale_id, revision, actor, verification, decision)
        return store.set_state(connection, sale, "CANCELLED", "Approval declined. Nothing charged.")
    if decision != "approve":
        raise Invalid("Explicit approval is required.")
    if time.time() >= sale["expires"]:
        return store.set_state(
            connection, sale, "EXPIRED", "Quote expired. Recalculate before proceeding."
        )

    customer = store.customer(connection, account)
    if customer["version"] != quote["customer_version"] or has_unresolved_order(connection, account):
        return store.set_state(connection, sale, "STALE", "Account changed or an order needs review.")

    draft = Draft(**sale["draft"])
    stock = store.stock(connection)
    try:
        current_quote = price(customer, draft, stock, revision)
    except Invalid as error:
        return store.set_state(connection, sale, "BLOCKED", str(error))

    if draft.scenario == "changed" and revision == 1:
        # The price-change scenario requires consent for a second revision.
        current_quote = price(customer, draft, stock, 2)
    if quote != current_quote:
        if current_quote["revision"] == revision:
            return store.set_state(connection, sale, "STALE", "Catalog changed. Start a fresh quote.")
        sale.update(quote=current_quote, expires=time.time() + QUOTE_LIFETIME)
        return store.set_state(
            connection, sale, "AWAITING_APPROVAL", "Price changed by $5 per month. Confirm v2."
        )

    record_approval(connection, sale_id, revision, actor, verification, decision)
    sale.update(telemetry=carrier(), executor=executor, approved_by=actor, step="RESERVE")
    sale.setdefault("correlation", new_reference("TX"))
    start_generation(sale, 1)
    store.log(
        connection, sale_id, "CONSENT", f"{actor} approved simulated quote v{revision} · {quote['rules']}"
    )
    return store.set_state(connection, sale, "PROCESSING", "Approved. Ready for inventory reservation.")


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
        raise Invalid("Resume on the original transaction engine.")

    if state == "PROCESSING":
        updated_at = connection.execute("SELECT ts FROM sales WHERE id=?", (sale_id,)).fetchone()[0]
        if time.time() - updated_at < RESUME_AFTER:
            raise Invalid("The workflow is active. Resume after 60 seconds without progress.")
        start_generation(sale, sale["generation"] + 1)
        return store.set_state(connection, sale, "PROCESSING", f"{actor} resumed {sale['step']}.")

    if state in PROVIDER_RECOVERY_STEPS:
        if not sale.get("provider"):
            if connection.execute("SELECT receipt FROM payments WHERE sale=?", (sale_id,)).fetchone():
                raise Invalid("Payment exists. Escalate for manual reconciliation.")
            return store.set_state(connection, sale, "VOID", "Legacy ledger confirmed no charge.")
        sale["step"] = PROVIDER_RECOVERY_STEPS[state]
        start_generation(sale, sale["generation"] + 1)
        return store.set_state(
            connection, sale, "PROCESSING", f"{actor} requested {sale['step'].lower()}."
        )

    if state == "ACTIVATION_PENDING":
        # Capture and account updates already committed. Only retry activation.
        store.log(connection, sale_id, "RECOVERY", f"{actor} requested activation retry.")
        customer = store.customer(connection, sale["account"])
        for line in customer["lines"]:
            if line["id"] in sale["affected"]:
                line["status"] = "Active"
        customer["version"] += 1
        store.save_customer(connection, customer)
        return store.set_state(
            connection, sale, "COMPLETE",
            "Retried activation only. Verified service without another payment.",
        )
    return sale
