"""Store accounts, quotes, approvals and order state in the Commerce ledger."""

import json
import time

from . import checkout, quotes
from .catalog import DEVICES, OPS, PLANS, SCENARIOS, TRADES, active, catalog, line
from .database import Database
from .models import Invalid, new_reference
from .pricing import price
from .rules import current as price_book


class Store(Database):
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
                lines.append(line(f"L{i + 1:03}-2", "Core", "Aero 10"))
            c = {
                "id": cid,
                "name": first[i % 12] + " " + last[(i // 12 + i) % 12],
                "region": "WEST" if i % 2 == 0 else "EAST",
                "locked": i % 13 == 2,
                "lines": lines,
                "version": 1,
            }
            self.save_customer(con, c)

    @staticmethod
    def save_customer(con, c):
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
    def customer(con, cid):
        row = con.execute("SELECT detail FROM customers WHERE id=?", (cid,)).fetchone()
        if not row:
            raise Invalid("No such demo account.")
        return json.loads(row[0])

    @staticmethod
    def stock(con):
        return dict(con.execute("SELECT * FROM stock"))

    def onboard(self, name, region):
        if not name.strip() or region not in ("WEST", "EAST"):
            raise Invalid("A demo name and store region are required.")
        c = {
            "id": new_reference("AC"),
            "name": name.strip(),
            "region": region,
            "locked": False,
            "lines": [],
            "version": 1,
        }
        with self.tx() as con:
            self.save_customer(con, c)
            self.log(con, c["id"], "ACCOUNT_CREATED", "Synthetic account opened")
        return c

    @staticmethod
    def log(con, sid, kind, note):
        # The audit entry and its outbound event commit with the ledger change.
        con.execute(
            "INSERT INTO audit(sale,kind,detail,ts) VALUES (?,?,?,?)",
            (sid, kind, note, time.time()),
        )

        con.execute(
            "INSERT INTO outbox_events(sale,kind,ts) VALUES(?,?,?)", (sid, kind, time.time())
        )

    def set_state(self, con, sale, state, note, event=None):
        sale["state"] = state
        con.execute(
            "INSERT INTO sales VALUES (?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET detail=excluded.detail, state=excluded.state, ts=excluded.ts",
            (sale["id"], sale["account"], state, json.dumps(sale), time.time()),
        )
        self.log(con, sale["id"], event or state, note)
        if state == "AWAITING_APPROVAL":
            con.execute(
                "INSERT INTO quotes VALUES(?,?,?)",
                (sale["id"], sale["quote"]["revision"], json.dumps(sale["quote"])),
            )
        return sale

    def quote(self, draft, key=None, *, actor="preview", run=None, proposal_record=None):
        """Estimate a draft, or save it under a reusable sale key for approval."""
        if not key:
            return self.estimate(draft)
        with self.tx() as connection:
            return quotes.save_quote(
                self, connection, draft, key, actor=actor, run=run,
                proposal_record=proposal_record,
            )

    def estimate(self, draft):
        with self.tx(write=False) as connection:
            customer = self.customer(connection, draft.account)
            return price(customer, draft, self.stock(connection))

    def has_sale(self, sale_id):
        with self.tx(write=False) as connection:
            return connection.execute("SELECT 1 FROM sales WHERE id=?", (sale_id,)).fetchone() is not None

    @staticmethod
    def get(con, sid):
        row = con.execute("SELECT detail FROM sales WHERE id=?", (sid,)).fetchone()
        if not row:
            raise Invalid("Unknown order reference.")
        return json.loads(row[0])

    def decide(self, sid, version, decision):
        from relay.workflows.steps import run_local

        return run_local(self, self.begin(sid, version, decision))

    def begin(self, sid, version, decision, actor="preview", verification=None, executor="local"):
        """Record consent for the current revision and commit the first executable step."""
        with self.tx() as connection:
            return checkout.begin_checkout(
                self, connection, self.get(connection, sid), version, decision,
                actor, verification, executor,
            )

    def recover(self, sid):
        from relay.workflows.steps import run_local

        return run_local(self, self.begin_recovery(sid))

    def begin_recovery(self, sid, actor="preview", executor="local"):
        """Resume the committed step or select the recovery action for the saved failure."""
        with self.tx() as connection:
            return checkout.begin_recovery(self, connection, self.get(connection, sid), actor, executor)

    def verify(self, con, actor, account):
        c = self.customer(con, account)
        ref = new_reference("VER")
        expires = time.time() + 600
        con.execute(
            "INSERT INTO customer_verifications VALUES(?,?,?,?,?)",
            (ref, actor, account, c["version"], expires),
        )
        self.log(con, account, "VERIFIED", f"{actor} verified demo customer · {ref}")
        return {"verification": ref, "expires": expires}

    def validate_verification(self, con, actor, account, ref):
        c = self.customer(con, account)
        if not con.execute(
            "SELECT 1 FROM customer_verifications WHERE id=? AND actor=? AND account=? AND version=? AND expires>?",
            (ref, actor, account, c["version"], time.time()),
        ).fetchone():
            raise Invalid("Verify this customer again before continuing.")

    def audit(self, con, sid):
        return [
            {"sale": s, "kind": k, "note": n, "time": t}
            for s, k, n, t in con.execute(
                "SELECT sale,kind,detail,ts FROM audit WHERE sale=? ORDER BY id", (sid,)
            )
        ]

    def view(self, sid):
        with self.tx(False) as con:
            sale = self.get(con, sid)
            history = [
                json.loads(r[0])
                for r in con.execute(
                    "SELECT detail FROM quotes WHERE sale=? ORDER BY revision", (sid,)
                )
            ]
            return dict(**sale, events=self.audit(con, sid), versions=history)

    def prior_run(self, account, run):
        with self.tx(False) as con:
            row = con.execute(
                "SELECT detail FROM traces WHERE id=? AND customer=?", (run, account)
            ).fetchone()
        return json.loads(row[0]) if row else None

    def trace(self, result):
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

    def snapshot(self):
        with self.tx() as con:
            # Expire abandoned quotes without requiring another order submission.
            for (record,) in con.execute(
                "SELECT detail FROM sales WHERE state='AWAITING_APPROVAL'"
            ).fetchall():
                sale = json.loads(record)
                if sale["expires"] <= time.time():
                    self.set_state(con, sale, "EXPIRED", "Expired before checkout.")

            return {
                "storeId": self.store_id,
                "rules": {
                    "version": price_book().version,
                    "monthly": price_book().monthly_promotion,
                },
                "customers": [
                    json.loads(r[0])
                    for r in con.execute("SELECT detail FROM customers ORDER BY id")
                ],
                "devices": catalog(self.stock(con)),
                "plans": PLANS,
                "scenarios": SCENARIOS,
                "actions": OPS,
                "trades": TRADES,
                "offers": {
                    reg: [k for k in ("PROMO-1024", "PROMO-1025") if active(k, reg)]
                    for reg in ("WEST", "EAST")
                },
                "sales": [
                    json.loads(r[0])
                    for r in con.execute("SELECT detail FROM sales ORDER BY ts DESC")
                ],
                "traces": [
                    json.loads(r[0])
                    for r in con.execute("SELECT detail FROM traces ORDER BY ts DESC LIMIT 40")
                ],
                "events": [
                    {"sale": s, "kind": k, "note": n, "time": t}
                    for s, k, n, t in con.execute(
                        "SELECT sale,kind,detail,ts FROM audit ORDER BY id DESC LIMIT 200"
                    )
                ],
            }
