"""Synthetic, single-store POS. Only this module can mutate an order."""

import json
import time
import uuid

from relay.telemetry import carrier

from .catalog import DEVICES, OPS, PLANS, SCENARIOS, TRADES, active, catalog, line
from .database import Database
from .models import Draft, Invalid
from .pricing import price
from .rules import current as price_book


def uid(prefix):
    return prefix + "-" + uuid.uuid4().hex[:12].upper()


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
            "id": uid("AC"),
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
        with self.tx(write=bool(key)) as con:
            if key:
                old = con.execute("SELECT detail FROM sales WHERE id=?", (key,)).fetchone()
                if old:
                    sale = json.loads(old[0])
                    if draft.model_dump() != sale["draft"]:
                        raise Invalid("Sale reference already used with a different cart.")
                    return sale
            c = self.customer(con, draft.account)
            q = price(c, draft, self.stock(con))
            if not key:
                return q
            if con.execute(
                "SELECT 1 FROM sales WHERE customer=? AND state IN ('REVIEW','ACTIVATION_PENDING','PROCESSING','PROVISION_PENDING')",
                (draft.account,),
            ).fetchone():
                raise Invalid("Resolve the previous order in Support first.")
            if run:
                record = con.execute(
                    "SELECT detail FROM traces WHERE id=? AND customer=?", (run, c["id"])
                ).fetchone()
                proposal = json.loads(record[0]) if record else proposal_record or {}
                if proposal and (proposal.get("id") != run or proposal.get("account") != draft.account):
                    raise Invalid("Proposal no longer matches the selected account.")
                if proposal.get("proposal") != draft.model_dump()["items"]:
                    raise Invalid("Proposal no longer matches the selected cart.")
                if proposal.get("actor", actor) != actor:
                    raise Invalid("Proposal belongs to a different staff member.")
                verified = proposal.get("transaction") or {}
                if proposal.get("workflow_version") and (
                    verified.get("customer_version") != q["customer_version"]
                    or verified.get("rules") != q["rules"]
                    or verified.get("estimated_monthly_cents") != q["monthly"]
                    or verified.get("due_today_cents") != q["due"]
                    or verified.get("breakdown") != q["rows"]
                ):
                    raise Invalid("The verified proposal changed. Ask the copilot for a fresh quote.")
            sale = {
                "id": key,
                "correlation": uid("TX"),
                "store": self.store_id,
                "actor": actor,
                "run": run,
                "account": c["id"],
                "name": c["name"],
                "draft": draft.model_dump(),
                "quote": q,
                "expires": time.time() + 900,
                "created": time.time(),
                "receipt": None,
            }
            return self.set_state(con, sale, "AWAITING_APPROVAL", "Quote v1 saved for 15 minutes")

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
        with self.tx() as con:
            sale = self.get(con, sid)
            state = sale["state"]
            q = sale["quote"]
            if q["revision"] != version:
                raise Invalid("This quote changed. Review the latest price.")
            if state != "AWAITING_APPROVAL":
                return sale
            if verification:
                self.validate_verification(con, actor, sale["account"], verification)
            if decision == "decline":
                con.execute(
                    "INSERT INTO approvals VALUES (?,?,?,?,?,?)",
                    (sid, version, actor, verification, decision, time.time()),
                )
                return self.set_state(con, sale, "CANCELLED", "Approval declined. Nothing charged.")
            if decision != "approve":
                raise Invalid("Explicit approval is required.")
            if time.time() >= sale["expires"]:
                return self.set_state(
                    con, sale, "EXPIRED", "Quote expired. Recalculate before proceeding."
                )
            c = self.customer(con, sale["account"])
            draft = Draft(**sale["draft"])
            stock = self.stock(con)
            scenario = draft.scenario
            if (
                c["version"] != q["customer_version"]
                or con.execute(
                    "SELECT 1 FROM sales WHERE customer=? AND state IN ('ACTIVATION_PENDING','REVIEW','PROCESSING','PROVISION_PENDING')",
                    (c["id"],),
                ).fetchone()
            ):
                return self.set_state(
                    con, sale, "STALE", "Account changed or an order needs review."
                )
            try:
                current = price(c, draft, stock, version)
            except Invalid as exc:
                return self.set_state(con, sale, "BLOCKED", str(exc))
            if scenario == "changed" and version == 1:
                current = price(c, draft, stock, 2)
            if q != current:
                if current["revision"] == version:
                    return self.set_state(
                        con, sale, "STALE", "Catalog changed. Start a fresh quote."
                    )
                sale.update(quote=current, expires=time.time() + 900)
                return self.set_state(
                    con, sale, "AWAITING_APPROVAL", "Price changed by $5 per month. Confirm v2."
                )
            con.execute(
                "INSERT INTO approvals VALUES (?,?,?,?,?,?)",
                (sid, version, actor, verification, decision, time.time()),
            )
            sale.update(
                telemetry=carrier(),
                executor=executor,
                approved_by=actor,
                step="RESERVE",
                generation=1,
            )
            sale.setdefault("correlation", uid("TX"))
            sale["workflow"] = sale["correlation"] + "-1"
            self.log(
                con, sid, "CONSENT", f"{actor} approved simulated quote v{version} · {q['rules']}"
            )
            return self.set_state(
                con, sale, "PROCESSING", "Approved. Ready for inventory reservation."
            )

    def recover(self, sid):
        from relay.workflows.steps import run_local

        return run_local(self, self.begin_recovery(sid))

    def begin_recovery(self, sid, actor="preview", executor="local"):
        with self.tx() as con:
            s = self.get(con, sid)
            if s.get("executor", executor) != executor and s["state"] in (
                "PROCESSING",
                "PROVISION_PENDING",
                "REVIEW",
            ):
                raise Invalid("Resume on the original transaction engine.")
            if s["state"] == "PROCESSING":
                if (
                    time.time()
                    - con.execute("SELECT ts FROM sales WHERE id=?", (sid,)).fetchone()[0]
                    < 60
                ):
                    raise Invalid(
                        "The workflow is active. Resume after 60 seconds without progress."
                    )
                s["generation"] += 1
                s["workflow"] = s["correlation"] + "-" + str(s["generation"])
                return self.set_state(con, s, "PROCESSING", f"{actor} resumed {s['step']}.")
            if s["state"] in ("PROVISION_PENDING", "REVIEW"):
                if not s.get("provider"):
                    if con.execute("SELECT receipt FROM payments WHERE sale=?", (sid,)).fetchone():
                        raise Invalid("Payment exists. Escalate for manual reconciliation.")
                    return self.set_state(con, s, "VOID", "Legacy ledger confirmed no charge.")
                s.update(
                    step="RETRY" if s["state"] == "PROVISION_PENDING" else "RECONCILE",
                    generation=s["generation"] + 1,
                )
                s["workflow"] = s["correlation"] + "-" + str(s["generation"])
                return self.set_state(
                    con, s, "PROCESSING", f"{actor} requested {s['step'].lower()}."
                )
            if s["state"] == "ACTIVATION_PENDING":
                self.log(con, sid, "RECOVERY", f"{actor} requested activation retry.")
                c = self.customer(con, s["account"])
                for a in c["lines"]:
                    if a["id"] in s["affected"]:
                        a["status"] = "Active"
                c["version"] += 1
                self.save_customer(con, c)
                return self.set_state(
                    con,
                    s,
                    "COMPLETE",
                    "Retried activation only. Verified service without another payment.",
                )
            return s

    def verify(self, con, actor, account):
        c = self.customer(con, account)
        ref = uid("VER")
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
