"""Test both imported connector flows against the real private Commerce routes."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient

from relay.agent_gateway.__main__ import issue_for_staff
from relay.agent_gateway.tool_routes import create_app as create_gateway
from relay.agent_gateway.connector_specs import connector_spec
from relay.agent_gateway.connector_keys import KEY_HEADER, KEY_LIFETIME, Platform
from relay.api.workspace_app import create_app
from relay.policies.index import Index
from relay.commerce.cart import CartDraft
from relay.commerce.ledger import CommerceLedger
from relay.order_execution.service import OrderExecutionService
from relay.access.verification_codes import issue


class AgentGateway(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(tempfile.TemporaryDirectory())
        self.password = "gateway-test-password"
        self.secret = "distinct-gateway-signing-secret-test"
        token = "gateway-test-private-commerce-token"
        self.enterContext(patch.dict("os.environ", {
            "RELAY_USERS": json.dumps({
                name: {"password": self.password, "role": name, "store": "014"}
                for name in ("manager", "sales", "support", "viewer")
            }),
            "RELAY_COPILOT_URL": "http://copilot:8018",
            "RELAY_COMMERCE_TO_COPILOT_TOKEN": "a-different-commerce-service-token",
            "RELAY_COPILOT_TO_COMMERCE_TOKEN": token,
            "RELAY_INTERNAL_HOST": "commerce",
        }))
        self.store = CommerceLedger(Path(directory) / "commerce.sqlite3", store_id="014")
        self.checkout = OrderExecutionService(self.store)
        commerce = create_app(Index("preview"), self.store)
        self.commerce = self.enterContext(TestClient(commerce))
        self.gateway = self.enterContext(TestClient(create_gateway(
            "http://commerce:8018", token, self.secret, transport=httpx.ASGITransport(app=commerce),
        )))

    def credential(self, platform, actor="manager", account="AC-1001"):
        self.commerce.auth = (actor, self.password)
        return {KEY_HEADER: issue_for_staff(
            self.commerce, self.secret, platform, actor, account, issue(self.store, account),
        )}

    def test_microsoft_reuses_pricing_without_saving_a_sale(self):
        auth = self.credential(Platform.MICROSOFT, "sales")
        context = self.gateway.get("/v1/microsoft/sales-context", headers=auth)
        self.assertEqual(context.status_code, 200, context.text)
        self.assertEqual(context.json()["account"], "AC-1001")
        self.assertEqual(context.headers["cache-control"], "no-store")
        self.assertFalse(next(d for d in context.json()["devices"] if d["sku"] == "mini")["in_stock"])
        draft = {
            "items": [{"action": "upgrade", "line": context.json()["lines"][0]["id"],
                       "sku": "air", "plan": "Plus"}],
            "maximum_monthly_cents": 8000,
            "minimum_data_gb": 30,
        }
        path = "/v1/microsoft/cart-preview"
        price = self.gateway.post(path, headers=auth, json=draft)
        self.assertEqual(price.status_code, 200, price.text)
        self.assertEqual(price.json()["monthly_cents"], 8000)
        self.assertTrue(price.json()["within_monthly_budget"])
        self.assertTrue(price.json()["meets_data_requirement"])
        over = self.gateway.post(path, headers=auth, json={
            **draft, "maximum_monthly_cents": 6000, "minimum_data_gb": 100,
        }).json()
        self.assertFalse(over["within_monthly_budget"])
        self.assertFalse(over["meets_data_requirement"])
        self.assertEqual(self.gateway.post(path, headers=auth, json={**draft, "account": "AC-1002"}).status_code, 422)
        self.assertEqual(self.store.workspace_snapshot()["sales"], [])

    def test_salesforce_investigates_only_the_verified_account(self):
        auth = self.credential(Platform.SALESFORCE, "support")
        for account in ("AC-1001", "AC-1002"):
            self.store.save_quote(CartDraft(account=account, scenario="provision", items=[
                {"action": "add", "sku": "air", "plan": "Plus"},
            ]), key="S-" + account)
            self.checkout.decide("S-" + account, 1, "approve")
        path = "/v1/salesforce/order-investigation"
        response = self.gateway.post(path, headers=auth, json={"sale_id": "S-AC-1001"})
        self.assertEqual(response.status_code, 200, response.text)
        order = response.json()
        self.assertEqual(order["state"], "PROVISION_PENDING")
        self.assertIn("eSIM provisioning retry", order["case_note"])
        self.assertTrue(order["events"])
        self.assertNotIn("note", order["events"][0])
        for sale_id in ("S-AC-1002", "S-missing"):
            self.assertEqual(self.gateway.post(path, headers=auth, json={"sale_id": sale_id}).status_code, 404)
        self.assertEqual(self.store.checkout_details("S-AC-1001")["state"], "PROVISION_PENDING")

    def test_keys_require_a_matching_platform_role_and_current_verification(self):
        salesforce = self.credential(Platform.SALESFORCE)
        microsoft = self.credential(Platform.MICROSOFT)
        path = "/v1/microsoft/sales-context"
        self.assertEqual(self.gateway.get(path).status_code, 401)
        self.assertEqual(self.gateway.get(path, headers=salesforce).status_code, 401)
        self.assertEqual(self.gateway.get(path, headers={KEY_HEADER: "forged"}).status_code, 401)
        with self.assertRaisesRegex(ValueError, "sell permission"):
            self.credential(Platform.MICROSOFT, "viewer")
        with patch("itsdangerous.timed.TimestampSigner.get_timestamp", return_value=0):
            expired = self.credential(Platform.MICROSOFT)
        self.assertGreater(KEY_LIFETIME, 0)
        self.assertEqual(self.gateway.get(path, headers=expired).status_code, 401)
        with self.store.tx() as db:
            db.execute("DELETE FROM customer_verifications")
        self.assertEqual(self.gateway.get(path, headers=microsoft).status_code, 403)

    def test_connector_exports_only_publish_the_platforms_actions(self):
        url = "https://agents.example.com"
        microsoft = connector_spec(Platform.MICROSOFT, url)
        salesforce = connector_spec(Platform.SALESFORCE, url)
        self.assertEqual(microsoft["swagger"], "2.0")
        self.assertEqual(microsoft["securityDefinitions"]["RelayKey"]["name"], KEY_HEADER)
        self.assertEqual(set(microsoft["paths"]), {"/v1/microsoft/sales-context", "/v1/microsoft/cart-preview"})
        self.assertEqual(salesforce["openapi"], "3.0.3")
        self.assertEqual(salesforce["servers"], [{"url": url}])
        self.assertEqual(set(salesforce["paths"]), {"/v1/salesforce/order-investigation"})
        for schema in microsoft["definitions"].values():
            for field in schema.get("properties", {}).values():
                self.assertNotIn("const", field)
                self.assertNotIn("exclusiveMinimum", field)
        for spec in (microsoft, salesforce):
            schemas = spec.get("definitions") or spec["components"]["schemas"]
            for operations in spec["paths"].values():
                for operation in operations.values():
                    response = operation["responses"]["200"]
                    schema = response.get("schema") or response["content"]["application/json"]["schema"]
                    self.assertIn(schema["$ref"].split("/")[-1], schemas)
