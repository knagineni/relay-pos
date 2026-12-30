"""Test policy search and static pages over a loopback socket with the preview backend."""
import json
import socket
import threading
import time
import unittest
import urllib.request
import urllib.error
from importlib.util import find_spec


@unittest.skipUnless(find_spec("fastapi") and find_spec("uvicorn"), "Requires FastAPI + Uvicorn")
class Api(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import uvicorn
        from relay.api.workspace_app import create_app
        from relay.policies.index import Index
        from relay.commerce.ledger import CommerceLedger
        from tempfile import TemporaryDirectory
        cls.temp=TemporaryDirectory()
        sock = socket.socket()
        sock.bind(("127.0.0.1", 0))
        cls.url = "http://127.0.0.1:%d" % sock.getsockname()[1]
        cls.server = uvicorn.Server(uvicorn.Config(create_app(Index("preview"),CommerceLedger(cls.temp.name+"/test.db")), log_level="error"))
        cls.thread = threading.Thread(target=cls.server.run,kwargs={"sockets":[sock]}, daemon=True)
        cls.thread.start()
        for _ in range(100):
            if cls.server.started:
                return
            time.sleep(.05)
        raise RuntimeError("Preview server failed to start")

    @classmethod
    def tearDownClass(cls):
        cls.server.should_exit = True
        cls.thread.join(timeout=5)
        cls.temp.cleanup()

    def query(self, **params):
        request = urllib.request.Request(self.url + "/api/search", data=json.dumps(params).encode(),
                                         headers={"Content-Type":"application/json"})
        with urllib.request.urlopen(request, timeout=5) as response:
            return json.load(response)

    def test_page(self):
        with urllib.request.urlopen(self.url+"/policies") as page:
            self.assertIn("Policy search", page.read().decode())
        with urllib.request.urlopen(self.url + "/api/info") as info:
            self.assertEqual(json.load(info)["mode"],"preview")

    def test_filter(self):
        args=dict(query="PROMO-1025", on="2026-12-27")
        self.assertEqual(self.query(**args)["results"],[])
        self.assertEqual(self.query(**args, region="WEST")["results"][0]["code"], "PROMO-1025")

    def test_api_search(self):
        self.assertEqual(self.query(query="What if checkout times out?")["results"][0]["code"],"ORD-202")

    def test_bad_request(self):
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            self.query(query="...",region="NORTH")
        self.assertEqual(ctx.exception.code,422)
