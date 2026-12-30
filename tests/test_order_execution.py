"""Behavior tests at the staff, agent, approval and execution boundaries."""

import json
import os
import tempfile
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from relay.api.workspace_app import create_app
from relay.policies.index import Index
from relay.contracts import RuleViolation
from relay.commerce.cart import CartDraft
from relay.commerce.ledger import CommerceLedger
from relay.order_execution.service import OrderExecutionService
from relay.access.verification_codes import issue
from relay.order_execution.steps import run_local, transition


def draft(scenario="normal"):
    return CartDraft(
        account="AC-1001",
        scenario=scenario,
        items=[dict(action="upgrade", line="L001-1", sku="air", plan="Plus")],
    )


class TestExecution(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.store = CommerceLedger(folder.name + "/pos.db")
        self.checkout = OrderExecutionService(self.store)
        self.idx = Index("preview")

    def count(self, table):
        with self.store.tx(False) as db:
            return db.execute("SELECT count(*) FROM " + table).fetchone()[0]

    def test_compensating_transitions(self):
        for scenario, expected in (
            ("order", "ORDER_FAILED"),
            ("reject", "PROVISION_FAILED"),
            ("decline", "DECLINED"),
        ):
            self.store.save_quote(draft(scenario), scenario)
            result = self.checkout.decide(scenario, 1, "approve")
            self.assertEqual(result["state"], expected)
            self.assertEqual(self.store.workspace_snapshot()["devices"]["air"]["stock"], 12)
            self.assertEqual("VOID" in result["provider"], scenario != "decline")
            self.assertEqual(self.count("payments"), 0)
            self.assertEqual(self.checkout.recover(scenario), result)
        with self.store.tx(False) as db:
            self.assertEqual(
                db.execute(
                    "SELECT count(*) FROM inventory_reservations WHERE state='RELEASED'"
                ).fetchone()[0],
                3,
            )

    def test_pre_capture_recovery(self):
        self.store.save_quote(draft("provision"), "sale")
        pending = self.checkout.decide("sale", 1, "approve")
        self.assertEqual(pending["state"], "PROVISION_PENDING")
        self.assertIsNone(pending["receipt"])
        self.assertEqual(self.count("payments"), 0)
        with self.assertRaises(RuleViolation):
            self.store.save_quote(draft(), "next")
        resumed = OrderExecutionService(CommerceLedger(self.store.path)).recover("sale")
        self.assertEqual(resumed["state"], "COMPLETE")
        self.assertEqual(self.checkout.recover("sale"), resumed)
        self.assertEqual(self.count("payments"), 1)
        self.assertEqual(self.count("approvals"), 1)
        self.assertIn("VERIFY", resumed["provider"])
        self.assertIn("CAPTURE", resumed["provider"])

    def test_replayed_step_and_restart(self):
        self.store.save_quote(draft(), "sale")
        self.store.record_quote_decision("sale", 1, "approve")
        for step in ("RESERVE", "AUTHORIZE", "ORDER", "PROVISION", "VERIFY", "CAPTURE"):
            first = transition(self.store, "sale", 1, step)
            self.assertEqual(transition(self.store, "sale", 1, step), first)
        self.assertEqual(self.count("payments"), 1)
        again = CommerceLedger(self.store.path)
        result = run_local(again, again.checkout_details("sale"))
        self.assertEqual(result["state"], "COMPLETE")
        self.assertEqual(self.count("payments"), 1)
        self.assertEqual(again.workspace_snapshot()["devices"]["air"]["stock"], 11)

    def test_change_book_blocks_old_approval(self):
        self.store.save_quote(draft(), "sale")
        with patch.dict(os.environ, RELAY_PRICE_BOOK="retail-v2"):
            self.assertEqual(self.store.estimate(draft())["due"], 2500)
            self.assertEqual(self.checkout.decide("sale", 1, "approve")["state"], "STALE")
        self.assertEqual(self.count("payments"), 0)

    def test_requote_evidence(self):
        self.store.save_quote(draft("changed"), "sale")
        self.checkout.decide("sale", 1, "approve")
        self.assertEqual([q["monthly"] for q in self.store.checkout_details("sale")["versions"]], [8000, 9000])
        self.assertEqual(self.count("approvals"), 0)
        self.checkout.decide("sale", 2, "approve")
        self.assertEqual(self.count("approvals"), 1)

    def test_staff_and_verification(self):
        password = "demo-only-password"
        users = {
            role: dict(role=role, password=password, store="014")
            for role in ("sales", "support", "manager", "viewer")
        }
        users["elsewhere"] = dict(role="manager", password=password, store="015")
        with (
            patch.dict(os.environ, RELAY_USERS=json.dumps(users), RELAY_DISABLE_AI="1"),
            TestClient(create_app(self.idx, self.store)) as api,
        ):
            self.assertEqual(api.get("/api/store").status_code, 401)
            self.assertEqual(api.get("/api/store", auth=("elsewhere", password)).status_code, 401)
            api.auth = ("sales", password)
            self.assertNotIn("Maya", api.get("/api/store").text)
            body = {"draft": draft("provision").model_dump(), "key": "S-" + "1" * 24}
            self.assertEqual(api.post("/api/quotes", json=body).status_code, 403)

            def verify():
                code = issue(self.store, "AC-1001")
                payload = {"account": "AC-1001", "code": code}
                ref = api.post("/api/verify", json=payload).json()["verification"]
                self.assertEqual(api.post("/api/verify", json=payload).status_code, 409)
                api.headers["X-Verification"] = ref

            verify()
            self.assertIn("Maya", api.get("/api/store").text)
            self.assertEqual(
                api.post(
                    "/api/assist", json={"account": "AC-1001", "question": "bill"}
                ).status_code,
                503,
            )
            self.assertEqual(
                api.post("/api/estimate", json={**body["draft"], "account": "AC-1002"}).status_code,
                403,
            )
            self.assertEqual(api.post("/api/quotes", json=body).status_code, 200)
            path = "/api/sales/" + body["key"]
            decision = {"version": 1, "decision": "approve"}
            self.assertEqual(api.post(path + "/decision", json=decision).status_code, 403)
            decision["consent"] = True
            api.auth = ("support", password)
            self.assertEqual(api.get(path).status_code, 403)
            verify()
            self.assertEqual(api.post(path + "/decision", json=decision).status_code, 403)
            api.auth = ("sales", password)
            verify()
            self.assertEqual(
                api.post(path + "/decision", json=decision).json()["state"], "PROVISION_PENDING"
            )
            self.assertEqual(api.post(path + "/recover", json={}).status_code, 403)
            api.auth = ("support", password)
            verify()
            prepare = self.store.prepare_order_recovery

            def expire_before_recovery(*args, **kwargs):
                with self.store.tx() as db:
                    db.execute("UPDATE customer_verifications SET expires=0 WHERE actor='support'")
                return prepare(*args, **kwargs)

            with patch.object(self.store, "prepare_order_recovery", side_effect=expire_before_recovery):
                self.assertEqual(api.post(path + "/recover", json={}).status_code, 409)
            self.assertEqual(self.store.checkout_details(body["key"])["state"], "PROVISION_PENDING")
            self.assertEqual(self.count("payments"), 0)
            verify()
            self.assertEqual(api.post(path + "/recover", json={}).json()["state"], "COMPLETE")
            self.assertEqual(api.get(path).status_code, 200)
            self.assertEqual(api.get("/api/events").status_code, 403)
            api.auth = ("manager", password)
            self.assertTrue(api.get("/api/events").json())

    def test_agent_evaluation(self):
        with TestClient(create_app(self.idx, self.store)) as api:
            for prompt, expected in [
                (
                    "I want to upgrade my phone, trade in my existing device, add a new line for my daughter and keep my monthly bill below $150.",
                    9000,
                ),
                ("Upgrade with 50 GB hotspot under $90", 8000),
                ("Upgrade with 50 GB hotspot below $80", None),
            ]:
                run = api.post(
                    "/api/assist", json={"account": "AC-1001", "line": "L001-1", "question": prompt}
                ).json()
                self.assertLessEqual(sum(t["detail"] == "preview_cart" for t in run["trace"]), 10)
                if expected is None:
                    self.assertFalse(run["proposal"])
                    continue
                self.assertEqual(run["transaction"]["estimated_monthly_cents"], expected)
                self.assertTrue(run["transaction"]["approval_required"])
                if expected == 9000:
                    self.assertEqual(
                        run["transaction"]["intent"], ["DEVICE_UPGRADE", "TRADE_IN", "ADD_LINE"]
                    )
            self.assertEqual(self.count("sales"), 0)
            self.assertGreater(self.count("tool_calls"), 0)
