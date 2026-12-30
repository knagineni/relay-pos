"""Price carts and save the exact terms a staff member can approve."""

import time

from .catalog import read_record
from relay.contracts import RuleViolation, new_reference
from .cart_pricing import price_cart

QUOTE_LIFETIME = 15 * 60
UNRESOLVED_ORDER_STATES = ("REVIEW", "ACTIVATION_PENDING", "PROCESSING", "PROVISION_PENDING")


def has_unresolved_order(connection, account):
    return connection.execute(
        "SELECT 1 FROM sales WHERE customer=? AND state IN (?, ?, ?, ?)",
        (account, *UNRESOLVED_ORDER_STATES),
    ).fetchone() is not None


def validate_proposal(proposal, *, run, draft, actor, quote):
    if proposal and (proposal.get("id") != run or proposal.get("account") != draft["account"]):
        raise RuleViolation("Proposal no longer matches the selected account.")
    if proposal.get("proposal") != draft["items"]:
        raise RuleViolation("Proposal no longer matches the selected cart.")
    if proposal.get("actor", actor) != actor:
        raise RuleViolation("Proposal belongs to a different staff member.")
    if proposal.get("workflow_version"):
        verified = proposal.get("transaction") or {}
        expected_terms = {
            "customer_version": quote["customer_version"],
            "rules": quote["rules"],
            "estimated_monthly_cents": quote["monthly"],
            "due_today_cents": quote["due"],
            "breakdown": quote["rows"],
        }
        if any(verified.get(field) != value for field, value in expected_terms.items()):
            raise RuleViolation("The verified proposal changed. Ask the copilot for a fresh quote.")


def save_quote(store, connection, draft, key, *, actor, run, proposal_record):
    draft_data = draft.model_dump()
    saved = connection.execute("SELECT detail FROM sales WHERE id=?", (key,)).fetchone()
    if saved:
        sale = read_record(saved[0])
        if draft_data != sale["draft"]:
            raise RuleViolation("Sale reference already used with a different cart.")
        return sale

    customer = store.read_account(connection, draft.account)
    quote = price_cart(customer, draft, store.equipment_stock(connection))
    if has_unresolved_order(connection, draft.account):
        raise RuleViolation("Resolve the previous order in Support first.")
    if run:
        record = connection.execute(
            "SELECT detail FROM traces WHERE id=? AND customer=?", (run, draft.account),
        ).fetchone()
        proposal = read_record(record[0]) if record else proposal_record or {}
        validate_proposal(proposal, run=run, draft=draft_data, actor=actor, quote=quote)

    sale = {
        "id": key,
        "correlation": new_reference("TX"),
        "store": store.store_id,
        "actor": actor,
        "run": run,
        "account": customer["id"],
        "name": customer["name"],
        "draft": draft_data,
        "quote": quote,
        "expires": time.time() + QUOTE_LIFETIME,
        "created": time.time(),
        "receipt": None,
    }
    return store.record_checkout_state(connection, sale, "AWAITING_APPROVAL", "Quote v1 saved for 15 minutes")
