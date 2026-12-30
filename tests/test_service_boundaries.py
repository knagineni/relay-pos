"""Exercise the Commerce and Copilot HTTP contracts using in-process transports."""

import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient

from relay.api.workspace_app import create_app
from relay.copilot.service_api import create_app as create_copilot
from relay.copilot.run_history import CopilotRunHistory
from relay.providers.order_operations import factory as create_provider, invoke
from relay.policies.index import Index
from relay.commerce.ledger import CommerceLedger


class ServiceBoundaries(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(tempfile.TemporaryDirectory())
        self.commerce_token = "commerce-only-credential-for-tests"
        self.copilot_token = "copilot-only-credential-for-tests"
        self.enterContext(patch.dict("os.environ", {
            "RELAY_USERS": json.dumps({
                "manager": {"role": "manager", "store": "014", "password": "manager-test-password"},
            }),
            "RELAY_COPILOT_URL": "http://copilot:8018",
            "RELAY_INTERNAL_HOST": "commerce",
            "RELAY_COMMERCE_TO_COPILOT_TOKEN": self.commerce_token,
            "RELAY_COPILOT_TO_COMMERCE_TOKEN": self.copilot_token,
        }))
        self.store = CommerceLedger(Path(directory) / "commerce.sqlite3", store_id="014")
        self.history = CopilotRunHistory(Path(directory) / "copilot.sqlite3")
        commerce = create_app(Index("preview"), self.store)
        copilot = create_copilot(
            self.history, "http://commerce:8018", self.commerce_token, self.copilot_token,
            transport=httpx.ASGITransport(app=commerce),
        )
        self.agent = self.enterContext(TestClient(copilot))
        self.web = self.enterContext(TestClient(commerce))
        with self.store.tx() as db:
            ref = self.store.record_account_verification(db, "manager", "AC-1001")["verification"]
        self.scope = dict(store="014", actor="manager", account="AC-1001", verification=ref)
        self.agent_auth = {"Authorization": "Bearer " + self.commerce_token}
        self.tool_auth = {"Authorization": "Bearer " + self.copilot_token}
        self.browser_auth = ("manager", "manager-test-password")

    def test_health_probes_follow_each_services_own_storage(self):
        self.assertEqual(self.web.get("/api/store").status_code, 401)
        self.assertEqual(self.web.get("/health/ready", headers={"Host": "wrong.test"}).status_code, 400)
        self.assertEqual(self.web.get("/health/ready").status_code, 200)
        self.assertEqual(self.agent.get("/health/ready").status_code, 200)
        with self.store.tx() as db:
            db.execute("ALTER TABLE sales RENAME TO sales_unavailable")
        unavailable = self.web.get("/health/ready")
        self.assertEqual(unavailable.status_code, 503)
        self.assertEqual(unavailable.json(), {"status": "unavailable"})
        self.assertEqual(self.web.get("/health/live").status_code, 200)
        self.assertEqual(self.agent.get("/health/ready").status_code, 200)
        with self.history.connect() as db:
            db.execute("ALTER TABLE runs RENAME TO runs_unavailable")
        self.assertEqual(self.agent.get("/health/ready").status_code, 503)
        self.assertEqual(self.agent.get("/health/live").status_code, 200)

    def test_provider_initializes_storage_and_rejects_premature_reconciliation(self):
        path = self.store.path.with_name("provider.sqlite3")
        with patch.dict("os.environ", RELAY_PROVIDER_DB=str(path), RELAY_PROVIDER_TOKEN=self.commerce_token):
            with TestClient(create_provider()) as provider:
                self.assertEqual(provider.get("/health/ready").status_code, 200)
                operation = {"reference": "TX-EXAMPLE", "amount": 100, "scenario": "unknown"}
                reconciled = {**operation, "action": "RECONCILE"}
                self.assertEqual(provider.post("/operations", json=reconciled, headers=self.agent_auth).status_code, 409)
                authorized = provider.post("/operations", json={**operation, "action": "AUTHORIZE"}, headers=self.agent_auth)
                self.assertEqual(authorized.json()["status"], "UNKNOWN")
                outcome = provider.post("/operations", json=reconciled, headers=self.agent_auth).json()
                self.assertEqual(outcome["status"], "NO_CHARGE")
                self.assertEqual(provider.post("/operations", json=reconciled, headers=self.agent_auth).json(), outcome)
                with sqlite3.connect(path) as db:
                    db.execute("ALTER TABLE provider_results RENAME TO provider_unavailable")
                self.assertEqual(provider.get("/health/ready").status_code, 503)
                self.assertEqual(provider.get("/health/live").status_code, 200)

    def test_proposal_stays_read_only_until_commerce_saves_it(self):
        response = self.agent.post("/internal/v1/runs", headers=self.agent_auth, json={
            "scope": self.scope, "question": {"account": "AC-1001", "question": "Upgrade with 50 GB hotspot under $90"},
        })
        self.assertEqual(response.status_code, 200, response.text)
        run = response.json()
        self.assertEqual(run["status"], "completed", run)
        self.assertTrue(run["proposal"], run)
        self.assertEqual(self.store.workspace_snapshot()["sales"], [])
        self.assertIsNone(self.store.find_copilot_run("AC-1001", run["id"]))
        self.assertIsNone(self.agent.post("/internal/v1/runs/lookup", headers=self.agent_auth, json={
            "scope": {**self.scope, "actor": "other-staff"}, "run": run["id"],
        }).json())
        submit = {"draft": {"account": "AC-1001", "items": run["proposal"]},
                  "key": "S-" + "a" * 24, "run": run["id"]}

        def call_copilot(_, path, body):
            return self.agent.post(path, headers=self.agent_auth, json=body).raise_for_status().json()

        def save(body):
            return self.web.post("/api/quotes", auth=self.browser_auth, json=body,
                                 headers={"X-Verification": self.scope["verification"]})

        with patch("relay.copilot.service_client.CopilotClient._post", new=call_copilot):
            forged = {**submit, "draft": {**submit["draft"], "items": [
                {**run["proposal"][0], "plan": "Ultra"},
            ]}}
            self.assertEqual(save(forged).status_code, 409)
            saved = save(submit)
            self.assertEqual(saved.status_code, 200, saved.text)
            self.assertEqual(saved.json()["state"], "AWAITING_APPROVAL")
        with patch("relay.copilot.service_client.CopilotClient._post", side_effect=httpx.ConnectError("offline")):
            self.assertEqual(save(submit).json(), saved.json())

    def test_service_tokens_and_verification_are_required(self):
        path = "/internal/v1/copilot/tools/account_summary"
        self.assertEqual(self.web.post(path, auth=self.browser_auth, json={"scope": self.scope}).status_code, 401)
        self.assertEqual(self.web.post(path, headers=self.agent_auth, json={"scope": self.scope}).status_code, 401)
        for change in ({"account": "AC-1002"}, {"actor": "other"}, {"store": "015"}, {"verification": None}):
            request = self.web.post(path, headers=self.tool_auth, json={"scope": {**self.scope, **change}})
            self.assertEqual(request.status_code, 403, request.text)
        self.assertEqual(self.web.post(path, headers=self.tool_auth, json={"scope": self.scope}).status_code, 200)
        self.assertEqual(self.agent.post("/internal/v1/runs/recent", headers=self.tool_auth, json=self.scope).status_code, 401)

    def test_mulesoft_keeps_operation_identity_across_retries(self):
        url = "https://sandbox.example/v1/operations"
        sale = {"correlation": "TX-EXAMPLE", "quote": {"due": 100}, "draft": {"scenario": "happy"}}
        response = httpx.Response(200, request=httpx.Request("POST", url), json={"status": "OK", "ref": "ref-123"})
        with patch.dict("os.environ", {"RELAY_MULESOFT_OPERATIONS_URL": url, "RELAY_MULESOFT_TOKEN": self.copilot_token}), \
                patch("relay.providers.mulesoft_operations.httpx.post", side_effect=[httpx.ReadTimeout("timeout"), response]) as post:
            with self.assertRaises(httpx.ReadTimeout):
                invoke(None, sale, "CAPTURE")
            self.assertEqual(invoke(None, sale, "CAPTURE"), {"status": "OK", "ref": "ref-123"})
        for call in post.call_args_list:
            self.assertEqual(call.kwargs["headers"]["Idempotency-Key"], "TX-EXAMPLE:CAPTURE")
            self.assertEqual(call.kwargs["json"], {"reference": "TX-EXAMPLE", "action": "CAPTURE", "amount": 100, "currency": "USD"})
