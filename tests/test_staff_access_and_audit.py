"""OIDC boundary and durable Kafka outbox tests."""

import base64
import json
import os
import tempfile
import time
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from itsdangerous import TimestampSigner

from relay.api.workspace_app import create_app
from relay.events.kafka_publisher import producer_config, publish_one
from relay.policies.index import Index
from relay.commerce.ledger import CommerceLedger


class FakeProducer:
    def __init__(self, error=None):
        self.error = error
        self.sent = []

    def produce(self, topic, key, value, on_delivery):
        self.sent.append((topic, key, json.loads(value)))
        on_delivery(self.error, None)

    def flush(self, timeout):
        return 0


class IdentityAndEvents(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.store = CommerceLedger(tmp.name + "/relay.db")

    def test_oidc_requires_valid_session_role_and_store(self):
        secret = "s" * 40
        config = {
            "RELAY_OIDC_ISSUER": "https://identity.example/realms/relay",
            "RELAY_OIDC_CLIENT_ID": "relay-web",
            "RELAY_OIDC_CLIENT_SECRET": "client-secret-long-enough",
            "RELAY_PUBLIC_URL": "https://relay.example",
            "RELAY_HOST": "relay.example",
            "RELAY_SESSION_SECRET": secret,
            "RELAY_USERS": "{}",
            "RELAY_PASSWORD": "",
        }
        with patch.dict(os.environ, config):
            app = create_app(Index("preview"), self.store)
            with TestClient(app, base_url="https://relay.example", follow_redirects=False) as client:
                self.assertEqual(client.get("/").headers["location"], "/auth/login")
                self.assertEqual(client.get("/api/store").status_code, 401)

                def cookie(role, store):
                    identity = {
                        "relay_identity": {
                            "sub": "stable-subject",
                            "display": "Sam",
                            "role": role,
                            "store": store,
                            "expires": time.time() + 600,
                        }
                    }
                    payload = base64.b64encode(json.dumps(identity).encode())
                    return TimestampSigner(secret).sign(payload).decode()

                client.cookies.set("relay_session", cookie("sales", "014"))
                result = client.get("/api/store")
                self.assertEqual(result.status_code, 200)
                self.assertEqual(result.json()["staff"]["name"], "Sam")
                self.assertEqual(result.json()["staff"]["auth"], "oidc")
                client.cookies.set("relay_session", cookie("sales", "other"))
                self.assertEqual(client.get("/api/store").status_code, 401)

    def test_oidc_callback_accepts_only_assigned_role_and_store(self):
        class FakeClient:
            claims = {}

            async def authorize_access_token(self, request):
                return {"userinfo": self.claims}

        fake = FakeClient()
        config = {
            "RELAY_OIDC_ISSUER": "https://identity.example/realms/relay",
            "RELAY_OIDC_CLIENT_ID": "relay-web",
            "RELAY_OIDC_CLIENT_SECRET": "client-secret-long-enough",
            "RELAY_PUBLIC_URL": "https://relay.example",
            "RELAY_HOST": "relay.example",
            "RELAY_SESSION_SECRET": "s" * 40,
            "RELAY_USERS": "{}",
            "RELAY_PASSWORD": "",
        }
        claims = {
            "iss": config["RELAY_OIDC_ISSUER"],
            "aud": config["RELAY_OIDC_CLIENT_ID"],
            "sub": "stable-subject",
            "preferred_username": "Sam",
            "relay_role": "sales",
            "relay_store": "014",
            "exp": time.time() + 600,
        }
        with patch.dict(os.environ, config), patch(
            "authlib.integrations.starlette_client.OAuth.register", return_value=fake
        ):
            app = create_app(Index("preview"), self.store)
            with TestClient(app, base_url="https://relay.example", follow_redirects=False) as client:
                fake.claims = {**claims, "relay_role": "admin"}
                self.assertEqual(client.get("/auth/callback").status_code, 403)
                fake.claims = {**claims, "relay_store": "other"}
                self.assertEqual(client.get("/auth/callback").status_code, 403)
                fake.claims = claims
                self.assertEqual(client.get("/auth/callback").status_code, 303)
                self.assertEqual(client.get("/api/store").json()["staff"]["role"], "sales")

    def test_outbox_marks_only_acknowledged_event(self):
        with self.store.tx() as db:
            self.store.append_audit_event(db, "S-demo", "ORDER_CREATED", "synthetic")
        failed = FakeProducer(error=RuntimeError("broker unavailable"))
        with self.assertRaises(RuntimeError):
            publish_one(self.store, failed, "relay.sales.v1")
        delivered = FakeProducer()
        self.assertTrue(publish_one(self.store, delivered, "relay.sales.v1"))
        self.assertEqual(delivered.sent[0][2]["id"], "014:1")
        self.assertFalse(publish_one(self.store, delivered, "relay.sales.v1"))

    def test_plaintext_kafka_requires_explicit_opt_in(self):
        with patch.dict(os.environ, {"RELAY_KAFKA_BOOTSTRAP": "localhost:9092", "RELAY_KAFKA_SECURITY_PROTOCOL": "PLAINTEXT", "RELAY_KAFKA_ALLOW_PLAINTEXT": ""}):
            with self.assertRaises(RuntimeError):
                producer_config()
