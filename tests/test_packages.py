"""Check the retail tool boundary and asset paths independently of the launch directory."""

import tempfile
import unittest
from contextlib import chdir
from pathlib import Path

from fastapi.testclient import TestClient

from relay.api.application import create_app
from relay.knowledge.index import Index
from relay.pos.models import Draft
from relay.pos.store import Store
from relay.tools.retail import RetailTools


class PackageTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.directory = Path(temp.name)
        self.store = Store(self.directory / "relay.sqlite3")

    def test_tools_without_transport(self):
        index = Index("preview")
        tools = RetailTools(self.store, index, "AC-1001")
        items = [{"action": "upgrade", "line": "L001-1", "sku": "air", "plan": "Plus"}]
        draft = Draft(account=tools.account, items=items)
        before = self.store.snapshot()
        self.assertEqual(tools.preview_cart(items)["quote"], self.store.quote(draft))
        self.assertEqual(self.store.snapshot(), before)

        sale = self.store.quote(draft, "sample")
        self.assertEqual(tools.inspect_order(sale["id"])["state"], "AWAITING_APPROVAL")
        other = RetailTools(self.store, index, "AC-1002")
        self.assertEqual(other.inspect_order(sale["id"]), other.inspect_order("missing"))
        self.assertIn("error", other.inspect_order("missing"))

    def test_assets_from_another_directory(self):
        with chdir(self.directory), TestClient(create_app(Index("preview"), self.store)) as api:
            self.assertGreater(api.get("/api/info").json()["documents"], 0)
            self.assertIn("Policy search", api.get("/policies").text)
            self.assertEqual(api.get("/style.css").status_code, 200)
            home = api.get("/").text
            if (Path(__file__).resolve().parents[1] / "ui/relay.js").exists():
                self.assertIn("/relay.js", home)
                self.assertEqual(api.get("/relay.js").status_code, 200)
            else:
                self.assertIn("Policy search", home)
