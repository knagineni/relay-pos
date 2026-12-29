"""One committed checkout transition per activity. Only an approved sale can advance."""

from relay.integrations.provider import invoke
from relay.pos.catalog import line
from relay.pos.models import Draft, Invalid
from relay.pos.pricing import money, price
from relay.pos.store import uid
from relay.telemetry import span

NEXT = {
    "AUTHORIZE": "ORDER",
    "ORDER": "PROVISION",
    "PROVISION": "VERIFY",
    "RETRY": "VERIFY",
    "VERIFY": "CAPTURE",
    "CAPTURE": "APPLY",
    "VOID": "RELEASE",
}


def transition(store, sid, generation, expected):
    with store.tx() as con:
        sale = store.get(con, sid)
        if (
            sale["state"] != "PROCESSING"
            or generation != sale["generation"]
            or expected != sale["step"]
        ):
            return sale
        with span(
            "checkout." + expected,
            parent=sale.get("telemetry"),
            sale=sid,
            correlation=sale["correlation"],
        ):
            return apply_step(store, con, sale, expected)


def apply_step(store, con, sale, expected):
    sid = sale["id"]
    q = sale["quote"]
    scenario = sale["draft"]["scenario"]

    def finish(state, note):
        sale["step"] = None
        return store.set_state(con, sale, state, note)

    def advance(step, note):
        sale["step"] = step
        return store.set_state(con, sale, "PROCESSING", note, event=expected)

    def compensate(state, reason):
        sale["failure"] = {"state": state, "step": expected, "reason": reason}
        return advance("VOID", reason)

    if expected == "RESERVE":
        import time

        if time.time() >= sale["expires"]:
            return finish("EXPIRED", "Quote expired while waiting for execution. Nothing charged.")
        customer = store.customer(con, sale["account"])
        try:
            validated = price(customer, Draft(**sale["draft"]), store.stock(con), q["revision"])
        except Invalid as exc:
            return finish("BLOCKED", str(exc))
        if validated != q:
            return finish("STALE", "Account or price book changed before reservation.")
        if scenario == "stockout":
            return finish("OUT_OF_STOCK", "Reservation failed. Nothing charged.")
        for sku, qty in q["stock"].items():
            con.execute("UPDATE stock SET qty=qty-? WHERE sku=?", (qty, sku))
            con.execute(
                "INSERT INTO inventory_reservations VALUES (?,?,?,?)", (sid, sku, qty, "HELD")
            )
        return advance("AUTHORIZE", "Eligibility revalidated and inventory held.")
    if expected == "RELEASE":
        for sku, qty in con.execute(
            "SELECT sku,qty FROM inventory_reservations WHERE sale=? AND state='HELD'", (sid,)
        ).fetchall():
            con.execute("UPDATE stock SET qty=qty+? WHERE sku=?", (qty, sku))
        con.execute("UPDATE inventory_reservations SET state='RELEASED' WHERE sale=?", (sid,))
        store.log(con, sid, "RELEASE", "Released inventory without capture.")
        return finish(sale["failure"]["state"], sale["failure"]["reason"])
    if expected == "APPLY":
        c = store.customer(con, sale["account"])
        affected = []
        for item in q["rows"]:
            ident = item["line"] or uid("LN")
            changed = line(ident, item["plan"], item["device"], item["installment"])
            changed.update(
                monthly=item["monthly"],
                credit=item["credit"],
                offer=item["offer"],
                status="Pending" if scenario == "activation" else "Active",
            )
            c["lines"] = [changed if a["id"] == ident else a for a in c["lines"]]
            if not item["line"]:
                c["lines"].append(changed)
            affected.append(ident)
        c["version"] += 1
        store.save_customer(con, c)
        con.execute("UPDATE inventory_reservations SET state='ALLOCATED' WHERE sale=?", (sid,))
        sale["affected"] = affected
        sale["receipt"] = con.execute(
            "SELECT receipt FROM payments WHERE sale=?", (sid,)
        ).fetchone()[0]
        store.log(con, sid, "ACCOUNT_UPDATED", "Account updated and receipt generated.")
        if scenario == "activation":
            return finish(
                "ACTIVATION_PENDING",
                "ACT-502 · Service dropped after capture. Retry activation only.",
            )
        return finish("COMPLETE", "Service verified. Receipt ready.")

    result = invoke(con, sale, expected)
    status = result["status"]
    sale.setdefault("provider", {})[expected] = result
    if expected == "RECONCILE":
        if (
            status != "NO_CHARGE"
            or con.execute("SELECT 1 FROM payments WHERE sale=?", (sid,)).fetchone()
        ):
            return finish("REVIEW", "Escalate payment mismatch. Do not resubmit.")
        sale["failure"] = dict(state="VOID", step="AUTHORIZE", reason="Ledger confirmed no charge.")
        return advance("RELEASE", "Confirmed no payment was captured.")
    if expected == "AUTHORIZE":
        if status == "UNKNOWN":
            return finish("REVIEW", "Uncertain authorization. Reconcile before resubmitting.")
        if status == "DECLINED":
            sale["failure"] = dict(state="DECLINED", step=expected, reason="Payment declined.")
            return advance("RELEASE", "Authorization declined.")
    if expected == "ORDER" and status == "REJECTED":
        return compensate("ORDER_FAILED", "Order creation rejected.")
    if expected == "PROVISION":
        if status == "TIMEOUT":
            return finish("PROVISION_PENDING", "ACT-502 · eSIM timed out before capture.")
        if status == "REJECTED":
            return compensate("PROVISION_FAILED", "eSIM rejected. Escalate to support.")
    if status != "OK":
        raise Invalid("Unexpected provider status. Investigate before continuing.")
    if expected == "CAPTURE":
        receipt = "RC-" + result["ref"][:12].upper()
        con.execute("INSERT INTO payments VALUES (?,?,?)", (sid, q["due"], receipt))
        store.log(con, sid, "PAYMENT", f"Recorded demo payment of {money(q['due'])}")
        if scenario == "timeout":
            store.log(con, sid, "TIMEOUT", "Simulated lost capture response.")
            if invoke(con, sale, "RECONCILE")["status"] != "CAPTURED":
                raise Invalid("Capture reconciliation failed.")
            store.log(con, sid, "RECONCILED", "Original capture found. No second payment.")
    return advance(NEXT[expected], f"{expected.title()} succeeded · {result['ref'][:12]}")


def run_local(store, sale):
    for _ in range(12):
        if sale["state"] != "PROCESSING":
            return sale
        if sale["executor"] != "local":
            raise Invalid("Workflow owned by Temporal.")
        sale = transition(store, sale["id"], sale["generation"], sale["step"])
    raise Invalid("Execution exceeded the step limit.")
