"""Offline regression suite. Set RETAIL_LIVE_TEST=1 to include the real DB and encoder."""
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from relay.knowledge import index as kb
from relay.knowledge import embeddings
from relay.gemma import explain
from relay.knowledge.checks import check


def vector(i):
    return [float(n == i) for n in range(384)]


class Stub:
    def documents(self, texts):
        return [vector(0 if "eSIM" in text else 1) for text in texts]

    def query(self, text):
        return vector(0)


class Retrieval(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.idx = kb.Index("lite", encoder=Stub())
        cls.plain = kb.Index("preview")

    def test_model_vector_checks(self):
        for bad in ([1]*768, [0]*384, [float('inf')]*384):
            with self.assertRaises(ValueError):
                embeddings.unit(bad)
        self.assertEqual(embeddings.unit([3.0] + [0]*383), vector(0))

    def test_query_prefix(self):
        from types import SimpleNamespace
        calls = []
        def encode(texts, batch_size):
            calls.extend(texts)
            return [vector(0) for _ in texts]
        with patch.dict("sys.modules", fastembed=SimpleNamespace(
                  TextEmbedding=lambda **kw: SimpleNamespace(embed=encode))):
            bge = embeddings.BGE()
            bge.documents(["policy"])
            bge.query("status")
            self.assertEqual(calls, ["policy", embeddings.PREFIX+"status"])

    def test_rrf(self):
        rows = kb.fuse(["B","A"], ["C","A"])
        self.assertEqual([d["code"] for d in rows],["A","B","C"])
        self.assertAlmostEqual(rows[0]["rrf"], 2/62)

    def test_rrf_duplicates(self):
        self.assertAlmostEqual(kb.fuse(["A","A"],[])[0]["rrf"], 1/61)

    def test_semantic_only(self):
        result = self.idx.search("abcdxyz")["results"]
        self.assertEqual([d["code"] for d in result], ["ACT-502"])
        self.assertNotIn("keyword_rank", result[0])

    def test_both_channels(self):
        doc = self.idx.search("eSIM activation error")["results"][0]
        self.assertEqual((doc["code"],doc["keyword_rank"],doc["semantic_rank"]), ("ACT-502",1,1))

    def test_filter_before_ranking(self):
        self.assertFalse(self.idx.search("eSIM",topic="Billing")["results"])

    def test_preview(self):
        doc = self.plain.search("checkout timeout")["results"][0]
        self.assertEqual(doc["code"],"ORD-202")
        self.assertNotIn("semantic_rank",doc)

    def test_unknown_code_no_fallback(self):
        result = self.idx.search("ACT-901 activation error")
        self.assertFalse(result["results"])
        self.assertEqual(result["unavailable"],["ACT-901"])

    def test_code_case_normalization(self):
        self.assertTrue(self.idx.search("Explain act–502")["results"][0]["exact"])

    def test_dates(self):
        for day, visible in (("2025-05-31",False), ("2025-06-01",True),
                             ("2025-08-31",True),("2025-09-01",False)):
            self.assertEqual(bool(self.idx.search("PROMO-0999",on=day)["results"]), visible)

    def test_region(self):
        self.assertFalse(self.idx.search("PROMO-1025",on="2026-07-01")["results"])
        self.assertTrue(self.idx.search("PROMO-1025",region="WEST",on="2026-07-01")["results"])

    def test_partial_match_suppresses_summary(self):
        r = self.idx.search("act-502 or ACT-999")
        self.assertEqual(len(r["results"]), 1)
        self.assertIsNone(explain(r))

    def test_no_match(self):
        self.assertEqual(self.plain.search("xyz")["results"],[])
        self.assertEqual(self.idx.search("!@#")["results"],[])

    def test_invalid(self):
        for kw in [dict(query=" "),dict(query="a"*501),dict(query="a",limit=0),
                   dict(query="abc",region="x"),dict(query="abc",topic="wrong")]:
            with self.assertRaises(ValueError):
                self.idx.search(**kw)

    def test_summary_checks_sources(self):
        for code in ("ACT-502","BILL-301"):
            response = {"message":{"content":json.dumps({"answer":"Check status","sources":[code]})}}
            with patch('urllib.request.urlopen',return_value=io.BytesIO(json.dumps(response).encode())):
                self.assertEqual(bool(explain(self.idx.search("ACT-502"))), code=="ACT-502")

    def test_readonly_guidance(self):
        from relay.lab import policy_help
        with patch("builtins.print") as log:
            policy_help(self.plain, "REQUOTE")
        self.assertIn("ORD-201", log.call_args.args[0])

    def test_duplicate_id(self):
        d = self.idx.docs["ACT-502"]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'policies.json'
            path.write_text(json.dumps([d,d]))
            with self.assertRaises(ValueError):
                kb.load_docs(path)


@unittest.skipUnless(os.environ.get("RETAIL_LIVE_TEST") == "1", "Enable with RETAIL_LIVE_TEST=1")
class Live(unittest.TestCase):
    def test_live_pg(self):
        db = kb.Index("postgres")
        check(db)
        self.assertEqual(db.digest, kb.Index('postgres', encoder=db.encoder).digest)
        self.assertTrue(db.search("esim activation", topic="Activation")["results"])
        self.assertFalse(db.search("PROMO-1025", region="EAST", on="2026-12-27")["results"])
        exact = db.search("ACT-502")["results"][0]
        self.assertTrue(exact["exact"])
        self.assertNotIn("semantic_rank", exact)
        for question, code in (
            ("Can I exchange my old handset for a discount?", "PROMO-1024"),
            ("What is the policy for a new line discount?", "PROMO-1025"),
            ("I never got my trade-in credit", "BILL-302"),
        ):
            hit = db.search(question, region="WEST", on="2026-12-27")["results"][0]
            self.assertEqual(hit["code"], code)
            self.assertEqual(hit["semantic_rank"], 1)
            self.assertIn("keyword_rank", hit)


if __name__ == '__main__':
    unittest.main()
