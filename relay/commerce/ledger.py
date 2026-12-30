"""Store accounts, quotes, approvals and order state in the Commerce ledger."""

import json
import time

from . import order_decisions, quotes
from .catalog import DEVICES, OPS, SCENARIOS, catalog, eligible_offers, line, rate_plans, read_record
from .database import Database
from relay.contracts import RuleViolation, new_reference
from .cart_pricing import price_cart
from .price_book import current as current_price_book


class CommerceLedger(Database):
    def seed(self, con):
        for sku, d in DEVICES.items():
            if sku != "own":
                con.execute("INSERT INTO stock VALUES (?,?)", (sku, d["stock"]))
        first = "Maya Elias Ava Sam Nia Jin Robin Nora Luis Luca Zoe Morgan".split()
        last = "Chen Rivera Brooks Park Iyer Reed Shah Carter Singh Silva Tan Ellis".split()
        for i in range(120):
            cid = f"AC-{1001 + i}"
            lines = [line(f"L{i + 1:03}-1", "Ultra" if i % 3 == 0 else "Plus")]
            if i % 4 == 1:
                lines.append(line(f"L{i + 1:03}-2", "Core", "Google Pixel 7"))
            c = {
                "id": cid,
                "name": first[i % 12] + " " + last[(i // 12 + i) % 12],
                "region": "WEST" if i % 2 == 0 else "EAST",
                "locked": i % 13 == 2,
                "lines": lines,
                "version": 1,
            }
            self.save_account(con, c)

    @staticmethod
    def save_account(con, c):
        # Carry verification forward for sessions on the immediately preceding account version.
        con.execute(
            "UPDATE customer_verifications SET version=? WHERE account=? AND version=?",
            (c["version"], c["id"], c["version"] - 1),
        )
        con.execute(
            "INSERT INTO customers VALUES(?,?) ON CONFLICT(id) DO UPDATE SET detail=excluded.detail",
            (c["id"], json.dumps(c)),
        )

    @staticmethod
    def read_account(con, cid):
        row = con.execute("SELECT detail FROM customers WHERE id=?", (cid,)).fetchone()
        if not row:
            raise RuleViolation("No such demo account.")
        return read_record(row[0])

    @staticmethod
    def equipment_stock(con):
        return dict(con.execute("SELECT * FROM stock"))

    def onboard(self, name, region):
        if not name.strip() or region not in ("WEST", "EAST"):
            raise RuleViolation("A demo name and store region are required.")
        c = {
            "id": new_reference("AC"),
            "name": name.strip(),
            "region": region,
            "locked": False,
            "lines": [],
            "version": 1,
        }
        with self.tx() as con:
            self.save_account(con, c)
            self.append_audit_event(con, c["id"], "ACCOUNT_CREATED", "Synthetic account opened")
        return c

    @staticmethod
    def append_audit_event(con, sid, kind, note):
        # The audit entry and its outbound event commit with the ledger change.
        con.execute(
            "INSERT INTO audit(sale,kind,detail,ts) VALUES (?,?,?,?)",
            (sid, kind, note, time.time()),
        )

        con.execute(
            "INSERT INTO outbox_events(sale,kind,ts) VALUES(?,?,?)", (sid, kind, time.time())
        )

    def record_checkout_state(self, con, sale, state, note, event=None):
        sale["state"] = state
        con.execute(
            "INSERT INTO sales VALUES (?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET detail=excluded.detail, state=excluded.state, ts=excluded.ts",
            (sale["id"], sale["account"], state, json.dumps(sale), time.time()),
        )
        self.append_audit_event(con, sale["id"], event or state, note)
        if state == "AWAITING_APPROVAL":
            con.execute(
                "INSERT INTO quotes VALUES(?,?,?)",
                (sale["id"], sale["quote"]["revision"], json.dumps(sale["quote"])),
            )
        return sale

    def save_quote(self, draft, key, *, actor="preview", run=None, proposal_record=None, verification=None):
        """Save an expiring quote under a reusable checkout key."""
        with self.tx() as connection:
            if verification:
                self.validate_verification(connection, actor, draft.account, verification)
            return quotes.save_quote(
                self, connection, draft, key, actor=actor, run=run,
                proposal_record=proposal_record,
            )

    def estimate(self, draft):
        with self.tx(write=False) as connection:
            customer = self.read_account(connection, draft.account)
            return price_cart(customer, draft, self.equipment_stock(connection))

    def has_checkout_record(self, sale_id):
        with self.tx(write=False) as connection:
            return connection.execute("SELECT 1 FROM sales WHERE id=?", (sale_id,)).fetchone() is not None

    @staticmethod
    def read_checkout_record(con, sid):
        row = con.execute("SELECT detail FROM sales WHERE id=?", (sid,)).fetchone()
        if not row:
            raise RuleViolation("Unknown order reference.")
        return read_record(row[0])

    def record_quote_decision(
        self, sid, version, decision, actor="preview", verification=None, executor="local",
    ):
        """Record consent for the current revision and commit the first executable step."""
        with self.tx() as connection:
            return order_decisions.begin_checkout(
                self, connection, self.read_checkout_record(connection, sid), version, decision,
                actor, verification, executor,
            )

    def prepare_order_recovery(self, sid, actor="preview", executor="local", *, verification=None):
        """Resume the committed step or select the recovery action for the saved failure."""
        with self.tx() as connection:
            sale = self.read_checkout_record(connection, sid)
            if verification:
                self.validate_verification(connection, actor, sale["account"], verification)
            return order_decisions.begin_recovery(self, connection, sale, actor, executor)

    def record_account_verification(self, con, actor, account):
        c = self.read_account(con, account)
        ref = new_reference("VER")
        expires = time.time() + 600
        con.execute(
            "INSERT INTO customer_verifications VALUES(?,?,?,?,?)",
            (ref, actor, account, c["version"], expires),
        )
        self.append_audit_event(con, account, "VERIFIED", f"{actor} verified demo customer · {ref}")
        return {"verification": ref, "expires": expires}

    def validate_verification(self, con, actor, account, ref):
        c = self.read_account(con, account)
        if not con.execute(
            "SELECT 1 FROM customer_verifications WHERE id=? AND actor=? AND account=? AND version=? AND expires>?",
            (ref, actor, account, c["version"], time.time()),
        ).fetchone():
            raise RuleViolation("Verify this customer again before continuing.")

    def checkout_audit_events(self, con, sid):
        return [
            {"sale": s, "kind": k, "note": n, "time": t}
            for s, k, n, t in con.execute(
                "SELECT sale,kind,detail,ts FROM audit WHERE sale=? ORDER BY id", (sid,)
            )
        ]

    def checkout_details(self, sid):
        with self.tx(False) as con:
            sale = self.read_checkout_record(con, sid)
            history = [
                read_record(r[0])
                for r in con.execute(
                    "SELECT detail FROM quotes WHERE sale=? ORDER BY revision", (sid,)
                )
            ]
            return dict(**sale, events=self.checkout_audit_events(con, sid), versions=history)

    def find_copilot_run(self, account, run):
        with self.tx(False) as con:
            row = con.execute(
                "SELECT detail FROM traces WHERE id=? AND customer=?", (run, account)
            ).fetchone()
        return read_record(row[0]) if row else None

    def record_copilot_run(self, result):
        with self.tx() as con:
            con.execute(
                "INSERT INTO traces VALUES (?,?,?,?)",
                (result["id"], result["account"], json.dumps(result), time.time()),
            )

            for i, step in enumerate(result["trace"]):
                if step["node"] == "MCP":
                    con.execute(
                        "INSERT INTO tool_calls VALUES (?,?,?,?)",
                        (result["id"], i, step["detail"], step["ms"]),
                    )

    def workspace_snapshot(self):
        snapshot = self.read_workspace()
        now = time.time()
        expired = [
            sale["id"] for sale in snapshot["sales"]
            if sale["state"] == "AWAITING_APPROVAL" and sale["expires"] <= now
        ]
        if not expired:
            return snapshot

        with self.tx() as con:
            for sid in expired:
                # Another request may have approved or revised the quote since the snapshot.
                sale = self.read_checkout_record(con, sid)
                if sale["state"] == "AWAITING_APPROVAL" and sale["expires"] <= time.time():
                    self.record_checkout_state(con, sale, "EXPIRED", "Expired before checkout.")
        return self.read_workspace()

    def read_workspace(self):
        with self.tx(False) as con:
            sales = [
                read_record(r[0])
                for r in con.execute("SELECT detail FROM sales ORDER BY ts DESC")
            ]
            book = current_price_book()
            return {
                "storeId": self.store_id,
                "rules": {
                    "version": book.version,
                    "monthly": book.monthly_promotion,
                    "months": book.months,
                },
                "customers": [
                    read_record(r[0])
                    for r in con.execute("SELECT detail FROM customers ORDER BY id")
                ],
                "devices": catalog(self.equipment_stock(con), book),
                "plans": rate_plans(book),
                "scenarios": SCENARIOS,
                "actions": OPS,
                "trades": {
                    condition: credit * book.months
                    for condition, credit in book.trade_credits.items()
                },
                "offers": {
                    reg: eligible_offers(reg)
                    for reg in ("WEST", "EAST")
                },
                "sales": sales,
                "traces": [
                    read_record(r[0])
                    for r in con.execute("SELECT detail FROM traces ORDER BY ts DESC LIMIT 40")
                ],
                "events": [
                    {"sale": s, "kind": k, "note": n, "time": t}
                    for s, k, n, t in con.execute(
                        "SELECT sale,kind,detail,ts FROM audit ORDER BY id DESC LIMIT 200"
                    )
                ],
            }
