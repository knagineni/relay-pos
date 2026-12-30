"""Local wireless upgrade lab, Python 3.10+. All prices, policies and accounts
are invented. No AT&T integration, network activation, or actual purchase.

python3 retail_workflow.py --test
python3 retail_workflow.py --case timeout --knowledge postgres
python3 retail_workflow.py --case changed --gemma
python3 retail_workflow.py --resume SALE_ID

By default, a scripted planner exercises the workflow offline. With --gemma
only fictional observations and a fixed goal go to Ollama on 127.0.0.1.
The model picks read tools and a plan. The Python policy independently
checks every choice. The terminal operator simulates customer consent.
Quoted sessions are saved to .relay/data/retail_lab.sqlite3.
This is a single-operator lab, not a production checkout or identity system.
"""

# SPDX-License-Identifier: MIT
import argparse
import json
import sqlite3
import time
import unittest
import urllib.request
import uuid
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import NamedTuple

from relay.gemma import MODEL
from relay.local_data import database_path

CASES = ("normal", "missing", "locked", "stockout", "changed", "timeout", "unknown")

GOAL = (
    "Upgrade my phone with at least 30 GB of data per month. "
    "Keep the combined service and device cost below my current bill. "
    "Find the cheapest qualifying option."
)
PLANS = {"Lite": (10, 3500), "Plus": (40, 5000), "Max": (100, 6500)}
QUOTE_LIFETIME = 15 * 60


class SavedSale(NamedTuple):
    scenario: str
    quote: dict
    state: str
    expires: int


def money(cents):
    return f"${cents / 100:.2f}"


def choose_model(options, facts):
    """Use constrained decoding. Never run model-provided code or arguments."""
    schema = {
        "type": "object",
        "properties": {"choice": {"type": "string", "enum": list(options)}},
        "required": ["choice"],
        "additionalProperties": False,
    }
    prompt = (
        "Choose one offered read tool to collect missing facts. When offered "
        "plan names, choose the cheapest qualifying plan. Prices are cents. "
        "Plan tuples mean [GB, monthly price]. Return only JSON with choice."
    )
    body = {
        "model": MODEL,
        "stream": False,
        "format": schema,
        "options": {"num_ctx": 4096, "num_predict": 512, "temperature": 0},
        "messages": [
            {"role": "system", "content": prompt},
            {
                "role": "user",
                "content": json.dumps({"goal": GOAL, "facts": facts, "choices": list(options)}),
            },
        ],
    }
    req = urllib.request.Request(
        "http://127.0.0.1:11434/api/chat",
        data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=120) as response:
        msg = json.load(response)["message"]["content"]
    return json.loads(msg)["choice"]


def investigate(case, choose=None, log=print):
    # Read-only synthetic tools. The sale owns the account scope.
    data = {
        "read_line": {
            "line": None if case == "missing" else "LINE-A",
            "locked": case == "locked",
            "current_cents": 8500,
        },
        "read_inventory": {
            "sku": "Demo 128",
            "available": case != "stockout",
            "monthly_cents": 2500,
            "months": 24,
        },
        "list_plans": PLANS,
    }
    facts = {}
    # Each tool can be used only once. Only the account check is initially available.
    for _ in range(len(data)):
        available = [k for k in data if k not in facts] if facts else ["read_line"]
        tool = choose(available, facts) if choose and len(available) > 1 else available[0]
        if tool not in available:
            return "INVALID_TOOL", None
        facts[tool] = data[tool]
        log(f"  {tool} → {facts[tool]}")
        line = facts["read_line"]
        if not line["line"]:
            return "ASK_FOR_LINE", None
        if line["locked"]:
            return "ACCOUNT_LOCKED", None
        if "read_inventory" in facts and not facts["read_inventory"]["available"]:
            return "OUT_OF_STOCK", None
    phone = facts["read_inventory"]
    valid = {
        name: fee + phone["monthly_cents"]
        for name, (gb, fee) in PLANS.items()
        if gb >= 30 and fee + phone["monthly_cents"] < line["current_cents"]
    }
    if not valid:
        return "NO_MATCH", None
    best = min(valid, key=valid.get)
    plan = choose(list(PLANS), facts) if choose else best
    log(f"  Proposed plan → {plan}")
    if plan != best:
        return "PLAN_REJECTED", None
    return "QUOTED", {
        "line": line["line"],
        "sku": phone["sku"],
        "plan": plan,
        "gb": PLANS[plan][0],
        "service": PLANS[plan][1],
        "device": phone["monthly_cents"],
        "months": phone["months"],
        "current": line["current_cents"],
        "version": 1,
    }


def connect(path):
    db = sqlite3.connect(path, isolation_level=None)
    db.executescript("""
        CREATE TABLE IF NOT EXISTS sales(
          id TEXT PRIMARY KEY, scenario TEXT, quote TEXT, status TEXT, expires INTEGER);
        CREATE TABLE IF NOT EXISTS orders(
          sale_id TEXT PRIMARY KEY, receipt TEXT UNIQUE, quote TEXT);
        CREATE TABLE IF NOT EXISTS events(
          sale_id TEXT, event TEXT, ts TEXT DEFAULT CURRENT_TIMESTAMP);
    """)
    return db


def event(db, sid, label):
    db.execute("INSERT INTO events(sale_id,event) VALUES(?,?)", (sid, label))


def start(db, case, quote):
    sid = uuid.uuid4().hex[:12]
    db.execute(
        "INSERT INTO sales VALUES(?,?,?,?,?)",
        (sid, case, json.dumps(quote), "QUOTED", int(time.time()) + QUOTE_LIFETIME),
    )
    event(db, sid, "QUOTED v1")
    return sid


def load(db, sid):
    row = db.execute(
        "SELECT scenario,quote,status,expires FROM sales WHERE id=?", (sid,)
    ).fetchone()
    if not row:
        raise ValueError("Sale ID not found. Run from the original folder.")
    scenario, quote, state, expires = row
    return SavedSale(scenario, json.loads(quote), state, expires)


def receipt(db, sid):
    row = db.execute("SELECT receipt FROM orders WHERE sale_id=?", (sid,)).fetchone()
    return row[0] if row else None


def status(db, sid, label):
    db.execute("UPDATE sales SET status=? WHERE id=?", (label, sid))
    event(db, sid, label)
    return label


def reconcile(db, sid):
    # Query by sale ID when the simulated response is lost.
    sale = load(db, sid)
    if sale.state != "SENT":
        return sale.state
    return status(db, sid, "CONFIRMED" if receipt(db, sid) else "MANUAL_REVIEW")


def submit(db, sid, version, approve):
    # Commit consent under a lock so duplicates cannot send the same sale twice.
    with db:
        db.execute("BEGIN IMMEDIATE")
        sale = load(db, sid)
        quote = sale.quote
        if sale.state != "QUOTED":
            return sale.state
        if quote["version"] != version:
            return "STALE_APPROVAL"
        if not approve:
            return status(db, sid, "DECLINED")
        if time.time() >= sale.expires:
            return status(db, sid, "EXPIRED")
        if sale.scenario == "changed" and version == 1:
            quote.update(service=quote["service"] + 500, version=2)
            db.execute(
                "UPDATE sales SET quote=?, expires=? WHERE id=?",
                (json.dumps(quote), int(time.time()) + QUOTE_LIFETIME, sid),
            )
            event(db, sid, "PRICE_CHANGED → QUOTED v2, fresh approval required")
            return "REQUOTE"
        if quote["service"] + quote["device"] >= quote["current"] or quote["gb"] < 30:
            return status(db, sid, "POLICY_BLOCK")
        event(db, sid, f"SIMULATED_CONSENT v{version}")
        status(db, sid, "SENT")

    # The synthetic order store commits separately from the workflow.
    if sale.scenario != "unknown":
        db.execute("INSERT INTO orders VALUES(?,?,?)", (sid, "DEMO-" + sid.upper(), json.dumps(quote)))
    if sale.scenario in ("timeout", "unknown"):
        event(db, sid, "RESPONSE_LOST → LOOK_UP_SALE_ID")
    return reconcile(db, sid)


def show(quote):
    total = quote["service"] + quote["device"]
    print(
        f"\nQuote v{quote['version']} · {quote['line']} · {quote['sku']} · {quote['plan']} {quote['gb']} GB"
    )
    print(
        f"Service {money(quote['service'])} + phone {money(quote['device'])} = "
        f"{money(total)}/month for {quote['months']} months"
    )
    print(
        f"Then {money(quote['service'])}/month if unchanged. Savings during financing "
        f"{money(quote['current'] - total)}/month. Fictional prices exclude taxes and fees."
    )


def policy_help(index, state):
    """Read-only guidance. No returned text or model output feeds order submission."""
    questions = {
        "QUOTED": "Compare monthly upgrade costs and phone installments",
        "ASK_FOR_LINE": "Select a wireless line for an upgrade",
        "ACCOUNT_LOCKED": "Account lock and upgrade eligibility",
        "OUT_OF_STOCK": "Out of stock device alternatives",
        "REQUOTE": "Reconfirm a changed quote",
        "EXPIRED": "Resume a paused transaction",
        "MANUAL_REVIEW": "Recover an order after a timeout",
        "CONFIRMED": "Prevent duplicate orders and retrieve the receipt",
    }
    if index and state in questions:
        hits = index.search(questions[state], limit=1)["results"]
        if hits:
            doc = hits[0]
            print(f"  Guidance [{doc['code']}] {doc['body']}")


def run(args):
    if args.knowledge:
        from relay.knowledge.index import Index

        knowledge = Index(args.knowledge)
    else:
        knowledge = None
    print("WIRELESS UPGRADE LAB  /  Simulated transactions only")
    db = connect(database_path("retail_lab.sqlite3"))
    try:
        sid = args.resume
        if not sid:
            print(GOAL, "\nPlanner:", MODEL if args.gemma else "scripted")
            start_time = time.monotonic()
            state, quote = investigate(args.case, choose_model if args.gemma else None)
            print(f"{state} · {time.monotonic() - start_time:.2f}s")
            if not quote:
                policy_help(knowledge, state)
                print("No order submitted. Resolve the issue before starting a new quote.")
                return
            sid = start(db, args.case, quote)
        print(f"Resume: python3 retail_workflow.py --resume {sid}")
        while True:
            sale = load(db, sid)
            quote = sale.quote
            state = sale.state
            if state == "SENT":
                state = reconcile(db, sid)
            if state != "QUOTED":
                break
            show(quote)
            policy_help(knowledge, "QUOTED" if quote["version"] == 1 else "REQUOTE")
            if time.time() >= sale.expires:
                state = submit(db, sid, quote["version"], True)
                break
            try:
                reply = input(
                    "Type APPROVE to simulate consent, NO to decline, or Enter to pause: "
                ).strip()
            except EOFError:
                reply = ""
            if reply not in ("APPROVE", "NO"):
                print("Paused. Quotes expire after 15 minutes.")
                return
            state = submit(db, sid, quote["version"], reply == "APPROVE")
            if state not in ("REQUOTE", "STALE_APPROVAL"):
                break
            print("Quote changed. Review the new terms before continuing.")
        for (label,) in db.execute(
            "SELECT event FROM events WHERE sale_id=? ORDER BY rowid", (sid,)
        ):
            print("  •", label)
        print("Outcome:", state, receipt(db, sid) or "")
        policy_help(knowledge, state)
    finally:
        db.close()


class Checks(unittest.TestCase):
    def setUp(self):
        self.db = connect(":memory:")
        self.addCleanup(self.db.close)

    def sale(self, case="normal"):
        return start(self.db, case, investigate(case, log=lambda *_: None)[1])

    def count(self):
        return self.db.execute("SELECT count(*) FROM orders").fetchone()[0]

    def test_missing_line(self):
        self.assertEqual(investigate("missing", log=str)[0], "ASK_FOR_LINE")

    def test_lock(self):
        self.assertEqual(investigate("locked", log=str)[0], "ACCOUNT_LOCKED")

    def test_stockout(self):
        self.assertEqual(investigate("stockout", log=str)[0], "OUT_OF_STOCK")

    def test_write_tool_rejected(self):
        self.assertEqual(investigate("normal", lambda *_: "buy", str)[0], "INVALID_TOOL")

    def test_unsuitable_plan(self):
        def fake(names, facts):
            return "Lite" if "Lite" in names else names[0]

        self.assertEqual(investigate("normal", fake, str)[0], "PLAN_REJECTED")

    def test_correct_model_path(self):
        def fake(names, facts):
            return "Plus" if "Plus" in names else names[-1]

        q = investigate("normal", fake, str)[1]
        self.assertEqual(q["service"] + q["device"], 7500)

    def test_decline(self):
        sid = self.sale()
        self.assertEqual(submit(self.db, sid, 1, False), "DECLINED")
        self.assertEqual(submit(self.db, sid, 1, True), "DECLINED")
        self.assertEqual(self.count(), 0)

    def test_expiry(self):
        sid = self.sale()
        self.db.execute("UPDATE sales SET expires=0")
        self.assertEqual(submit(self.db, sid, 1, True), "EXPIRED")
        self.assertEqual(self.count(), 0)

    def test_price_change(self):
        sid = self.sale("changed")
        self.assertEqual(submit(self.db, sid, 1, True), "REQUOTE")
        self.assertEqual(submit(self.db, sid, 1, True), "STALE_APPROVAL")
        self.assertEqual(self.count(), 0)
        self.assertEqual(submit(self.db, sid, 2, True), "CONFIRMED")
        self.assertEqual(self.count(), 1)

    def test_duplicate(self):
        sid = self.sale()
        for _ in range(3):
            self.assertEqual(submit(self.db, sid, 1, True), "CONFIRMED")
        self.assertEqual(self.count(), 1)

    def test_lost_response(self):
        self.assertEqual(submit(self.db, self.sale("timeout"), 1, True), "CONFIRMED")
        self.assertEqual(self.count(), 1)

    def test_ambiguous(self):
        sid = self.sale("unknown")
        for _ in range(2):
            self.assertEqual(submit(self.db, sid, 1, True), "MANUAL_REVIEW")
        self.assertEqual(self.count(), 0)

    def test_restart(self):
        with TemporaryDirectory() as d:
            path = str(Path(d) / "test.sqlite")
            db = connect(path)
            sid = start(db, "normal", investigate("normal", log=str)[1])
            db.close()
            db = connect(path)
            self.assertEqual(submit(db, sid, 1, True), "CONFIRMED")
            db.close()


def main():
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--case", choices=CASES, default="normal")
    parser.add_argument("--resume", metavar="SALE_ID")
    parser.add_argument("--gemma", action="store_true", help="use local Ollama for new quotes")
    parser.add_argument(
        "--knowledge",
        choices=("postgres", "lite", "preview"),
        help="show read-only policy guidance",
    )
    parser.add_argument(
        "--test", action="store_true", help="offline checks with synthetic model responses"
    )
    args = parser.parse_args()
    if args.test:
        unittest.main(module=__name__, argv=["retail_workflow.py"], verbosity=2)
    try:
        run(args)
    except (OSError, ValueError, KeyError, TypeError, sqlite3.Error) as exc:
        raise SystemExit(
            f"Stopped: {exc}. Check local Ollama if using --gemma. "
            "If a sale ID was shown, resume it to inspect status."
        )
