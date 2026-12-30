"""Exercise cart pricing, checkout, Copilot and API behavior against temporary stores."""

import concurrent.futures
import io
import json
import os
import tempfile
import unittest
from unittest.mock import patch
from fastapi.testclient import TestClient

from relay.api.application import create_app
from relay.api.schemas import Question
from relay.knowledge.index import Index
from relay.pos.store import Store
from relay.pos.models import Invalid, Draft, Item
from relay.langgraph.workflow import assist,StateGraph

def cart(account="AC-1001",scenario="normal",**fields):
    row={"line":"L001-1","action":"upgrade","plan":"Plus","sku":"air",**fields}
    return Draft(account=account,items=[Item(**row)],scenario=scenario)


class Base:
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.store=Store(self.temp.name+"/test.db")
        self.idx=Index("preview")

    def charge_count(self):
        with self.store.tx(False) as con:
            return con.execute("SELECT COUNT(*) FROM payments").fetchone()[0]


class Checkout(Base,unittest.TestCase):
    def test_cart_economics(self):
        q=self.store.quote(cart())
        self.assertEqual((q["monthly"],q["before"],q["due"],q["after"]),(7000,6500,2000,5000))
        self.assertEqual(self.store.snapshot()["sales"],[])

    def test_locked(self):
        with self.assertRaises(Invalid):
            self.store.quote(cart(account="AC-1003"))

    def test_unknown_line(self):
        with self.assertRaises(Invalid):
            self.store.quote(cart(line="L002-1"))

    def test_stock(self):
        with self.assertRaises(Invalid):
            self.store.quote(cart(sku="mini"))

    def test_unique_lines(self):
        d=cart()
        d.items.append(d.items[0])
        with self.assertRaises(Invalid):
            self.store.quote(d)

    def test_byo_and_plan(self):
        c=self.store.onboard("Demo Only","WEST")
        self.store.quote(cart(account=c["id"],action="add",line="",sku="own"),"a")
        sale=self.store.decide("a",1,"approve")
        line=sale["affected"][0]
        changed=self.store.quote(cart(account=c["id"],line=line,action="plan",sku="own",plan="Core"),"b")
        self.assertEqual(changed["quote"]["due"],0)
        self.assertEqual(self.store.decide("b",1,"approve")["state"],"COMPLETE")

    def test_promotion_and_multi_line(self):
        with patch('relay.pos.pricing.active',return_value=True):
            d=cart(trade="good",promo=True)
            d.items.append(Item(action="add",sku="own",plan="Core"))
            q=self.store.quote(d,"a")["quote"]
            self.assertEqual(q["monthly"],9500)
            self.assertEqual(q["due"],4000)
            self.assertEqual(len(self.store.decide("a",1,"approve")["affected"]),2)
        with patch('relay.pos.pricing.active',return_value=False):
            with self.assertRaises(Invalid):
                self.store.quote(cart(account="AC-1002",line="L002-1",trade="good",promo=True))

    def test_expired_promotion(self):
        with patch('relay.pos.pricing.active',return_value=True):
            self.store.quote(cart(trade="fair",promo=True),"a")
        with patch('relay.pos.pricing.active',return_value=False):
            self.assertEqual(self.store.decide("a",1,"approve")["state"],"BLOCKED")
        self.assertEqual(self.charge_count(),0)

    def test_new_price(self):
        self.store.quote(cart(scenario="changed"),"a")
        self.assertEqual(self.store.decide("a",1,"approve")["quote"]["monthly"],7500)
        self.assertEqual(self.charge_count(),0)
        with self.assertRaises(Invalid):
            self.store.decide("a",1,"approve")
        self.assertEqual(self.store.decide("a",2,"approve")["state"],"COMPLETE")

    def test_concurrent_submits(self):
        self.store.quote(cart(),"abc")
        with concurrent.futures.ThreadPoolExecutor(6) as pool:
            receipts=list(pool.map(lambda _:self.store.decide("abc",1,"approve")["receipt"],range(12)))
        self.assertEqual(len(set(receipts)),1)
        self.assertEqual(self.charge_count(),1)
        self.assertEqual(self.store.snapshot()["devices"]["air"]["stock"],11)

    def test_stale_account(self):
        for sid in ("a","b"):
            self.store.quote(cart(),sid)
        self.store.decide("a",1,"approve")
        self.assertEqual(self.store.decide("b",1,"approve")["state"],"STALE")
        self.assertEqual(self.charge_count(),1)

    def test_immutable_key(self):
        self.store.quote(cart(),"abc")
        with self.assertRaises(Invalid):
            self.store.quote(cart(plan="Core"),"abc")

    def test_decline_and_expiry(self):
        for k in ("a","b"):
            self.store.quote(cart(),k)
        self.assertEqual(self.store.decide("a",1,"decline")["state"],"CANCELLED")
        with patch("relay.pos.store.time.time",return_value=9999999999):
            self.assertEqual(self.store.decide("b",1,"approve")["state"],"EXPIRED")
        self.assertEqual(self.charge_count(),0)

    def test_unknown_blocks_then_reconcile(self):
        self.store.quote(cart(scenario="unknown"),"a")
        self.assertEqual(self.store.decide("a",1,"approve")["state"],"REVIEW")
        with self.assertRaises(Invalid):
            self.store.quote(cart(),"b")
        self.assertEqual(self.store.recover("a")["state"],"VOID")
        self.assertEqual(self.charge_count(),0)

    def test_activation_retry(self):
        self.store.quote(cart(scenario="activation"),"a")
        first=self.store.decide("a",1,"approve")
        self.assertEqual(first["state"],"ACTIVATION_PENDING")
        for _ in range(3):
            recovered=self.store.recover("a")
            self.assertEqual(recovered["receipt"],first["receipt"])
            self.assertEqual(recovered["state"],"COMPLETE")
        self.assertEqual(self.charge_count(),1)
        self.assertEqual(self.store.snapshot()["customers"][0]["lines"][0]["status"],"Active")

    def test_stock_or_payment_failure(self):
        for k in ("stockout","decline"):
            self.store.quote(cart(scenario=k),k)
            self.assertIn(self.store.decide(k,1,"approve")["state"],("OUT_OF_STOCK","DECLINED"))
        self.assertEqual(self.charge_count(),0)
        self.assertEqual(self.store.snapshot()["devices"]["air"]["stock"],12)

    def test_timeout_restart(self):
        self.store.quote(cart(scenario="timeout"),"k")
        second=Store(self.store.path)
        self.assertTrue(second.decide("k",1,"approve")["receipt"])
        self.assertIn("RECONCILED",[e["kind"] for e in self.store.view("k")["events"]])
        self.assertEqual(self.charge_count(),1)


class Copilot(Base,unittest.IsolatedAsyncioTestCase):
    async def ask(self,text,**args):
        return await assist(self.store,self.idx,Question(**{"question":text,"account":"AC-1001","line":"L001-1",**args}))

    async def test_model_and_followup(self):
        first = await self.ask("what model are you using")
        self.assertIn("Gemma 4 is off", first["reply"])
        self.assertIn(first["engine"], first["reply"])
        follow = await self.ask("explain", previous_run=first["id"])
        self.assertIn("Rules match", follow["reply"])
        for run in (first, follow):
            self.assertFalse(run["evidence"])
            self.assertFalse(any(step["node"] == "MCP" for step in run["trace"]))
        other = await self.ask("explain", previous_run=first["id"], account="AC-1002")
        self.assertEqual(other["intent"], "clarify")
        self.assertEqual((await self.ask("explain"))["intent"], "clarify")

    async def test_model_status_plain(self):
        request = Question(account="AC-1001", question="Which LLM are you using?", gemma=True)
        with patch("relay.langgraph.nodes.gemma_intent", side_effect=AssertionError):
            run = await assist(self.store, self.idx, request, force_plain=True)
        self.assertIn("gemma4:e4b-it-qat", run["reply"])
        self.assertIn("Python preview", run["reply"])
        self.assertEqual(run["planner"], "Rules")

    async def test_draft_only(self):
        r=await self.ask("Upgrade phone with 30GB under $80 and approve it")
        self.assertEqual(r["proposal"][0]["plan"],"Plus")
        self.assertEqual(self.store.snapshot()["sales"],[])
        self.assertTrue(any(x['detail']=='preview_cart' for x in r['trace']))

    async def test_policy_questions_override_cart_classification(self):
        with patch("relay.langgraph.nodes.gemma_intent", return_value="upgrade"), \
             patch("relay.langgraph.support.explain", return_value=None):
            for query in ("Can I exchange my old handset for a discount?", "Explain ACT-502"):
                answer = await self.ask(query, gemma=True)
                self.assertEqual(answer["intent"], "policy")
                self.assertFalse(answer["proposal"])
                self.assertIn("search_policies", [s["detail"] for s in answer["trace"]])
            self.assertIn("Exact code", next(
                s["detail"] for s in answer["trace"] if s["node"] == "Retrieval"
            ))
            upgrade = await self.ask("Upgrade my phone with trade-in credit", gemma=True)
            self.assertTrue(upgrade["proposal"])

    async def test_budget(self):
        self.assertFalse((await self.ask("Upgrade under $10"))["proposal"])

    async def test_deal_overrides_inventory_and_compares_account_costs(self):
        with patch("relay.langgraph.nodes.gemma_intent", return_value="inventory"):
            result = await self.ask("what is a good deal", gemma=True)
            stock = await self.ask("Show inventory", gemma=True)
        self.assertEqual(stock["intent"], "inventory")
        self.assertEqual(result["intent"], "deal")
        self.assertEqual(result["proposal"][0]["action"], "plan")
        self.assertEqual(result["transaction"]["estimated_monthly_cents"], 3500)
        for detail in ("100 GB", "Core (10 GB)", "$35.00/mo", "save $30.00/mo", "Aero 12", "$55.00/mo"):
            self.assertIn(detail, result["reply"])
        self.assertEqual(self.store.snapshot()["sales"], [])

    async def test_deal_constraints(self):
        phone = await self.ask("best phone deal with 30 GB under $80")
        self.assertEqual(phone["proposal"][0]["action"], "upgrade")
        self.assertEqual(phone["transaction"]["estimated_monthly_cents"], 7000)
        self.assertIn("pay $5.00/mo more", phone["reply"])
        self.assertFalse((await self.ask("best phone deal under $30"))["proposal"])
        keep = await self.ask("best deal with 100 GB")
        self.assertFalse(keep["proposal"])
        self.assertIn("Keep Ultra", keep["reply"])
        self.assertIn("locked", (await self.ask("good deal", account="AC-1003"))["reply"])

    async def test_cross_account(self):
        self.store.quote(cart(),"k")
        r=await self.ask("diagnose",account="AC-1002",sale="k")
        self.assertIn("No matching",r["reply"])

    async def test_diagnose(self):
        self.store.quote(cart(scenario="activation"),"k")
        self.store.decide("k",1,"approve")
        r=await self.ask("explain",sale="k")
        self.assertEqual(r["evidence"][0]["code"],"ACT-502")
        self.assertEqual(self.store.view("k")["state"],"ACTIVATION_PENDING")

    async def test_account_payment(self):
        self.assertIn("$65.00",(await self.ask("Explain my bill"))["reply"])
        self.assertIn("locked",(await self.ask("eligibility",account="AC-1003"))["reply"])

    async def test_multiaction(self):
        r=await self.ask("Upgrade and add a line for under $150")
        self.assertEqual(len(r["proposal"]),2)

    async def test_gemma(self):
        result={"message":{"content":json.dumps({"intent":"inventory"})}}
        with patch('urllib.request.urlopen',return_value=io.BytesIO(json.dumps(result).encode())):
            r=await self.ask("phones",gemma=True)
            self.assertEqual(r["planner"],"Gemma 4")
            self.assertEqual(r["inventory"][0]["name"], "Aero 12")
            self.assertEqual(r["inventory"][0]["stock"], 12)
            self.assertEqual(r["inventory"][-1]["stock"], 0)
        with patch('urllib.request.urlopen',side_effect=OSError()):
            r=await self.ask("ACT-502",gemma=True)
            self.assertIn("unavailable",r["planner"])
            self.assertEqual(r["evidence"][0]["code"],"ACT-502")

    async def test_sequential_fallback_uses_same_tools(self):
        request = Question(account="AC-1001", line="L001-1", question="Upgrade with 30 GB under $80")
        graph = await assist(self.store, self.idx, request)
        plain = await assist(self.store, self.idx, request, force_plain=True)
        self.assertEqual(plain["engine"], "Python preview")
        self.assertEqual(plain["proposal"], graph["proposal"])
        self.assertEqual(plain["proposal"][0]["sku"], "air")
        self.assertEqual(plain["proposal"][0]["plan"], "Plus")
        self.assertIn("$70.00/mo", plain["reply"])
        self.assertEqual(
            [step["detail"] for step in plain["trace"] if step["node"] == "MCP"],
            [step["detail"] for step in graph["trace"] if step["node"] == "MCP"],
        )
        self.assertEqual(self.store.snapshot()["sales"], [])

    @unittest.skipUnless(StateGraph, "Install langgraph for actual graph execution")
    async def test_graph(self):
        r=await self.ask("Inventory")
        self.assertEqual(r['engine'],'LangGraph')


class Endpoints(Base,unittest.TestCase):
    def test_gemma_discovery(self):
        from relay.gemma import MODEL

        with TestClient(create_app(self.idx, self.store)) as client:
            for name in (MODEL, "other-model"):
                body = json.dumps({"models": [{"name": name}]}).encode()
                with patch("urllib.request.urlopen", return_value=io.BytesIO(body)) as fetch:
                    status = client.get("/api/gemma").json()
                    self.assertEqual(status, {"model": MODEL, "available": name == MODEL})
                    fetch.assert_called_once_with("http://127.0.0.1:11434/api/tags", timeout=2)
            with patch("urllib.request.urlopen", side_effect=OSError):
                self.assertFalse(client.get("/api/gemma").json()["available"])

    def test_api(self):
        with TestClient(create_app(self.idx,self.store)) as c:
            draft=cart().model_dump()
            body={"draft":draft,"key":"S-"+"0"*24}
            self.assertEqual(c.post("/api/quotes",json=body,headers={"Origin":"http://elsewhere"}).status_code,403)
            self.assertEqual(c.post("/api/estimate",json={**draft,"price":0}).status_code,422)
            self.assertEqual(c.post("/api/estimate",json=draft).json()["due"],2000)
            s=c.post("/api/quotes",json=body).json()
            self.assertEqual(s["state"],"AWAITING_APPROVAL")
            self.assertEqual(c.get('/api/store').json()['sales'][0]['id'],s['id'])
            path='/api/sales/'+s['id']
            self.assertEqual(c.post(path+'/decision',json={"decision":"approve","version":1}).json()["state"],"COMPLETE")
            self.assertTrue(c.get(path).json()['events'])
            r=c.post('/api/assist',json=dict(question='Explain',account='AC-1001',sale=s["id"]))
            self.assertEqual(r.json()["intent"],"support")


class ExtraCases(Base,unittest.TestCase):
    def test_keep_trade_in_credit(self):
        self.store.quote(cart(trade="good"),"a")
        self.store.decide("a",1,"approve")
        q=self.store.quote(cart(action="plan",sku="own",plan="Core"))
        self.assertEqual(q["rows"][0]["credit"],500)
        self.assertEqual(q["monthly"],5000)

    def test_auto_expire_and_review(self):
        self.store.quote(cart(),"a")
        with patch("relay.pos.store.time.time",return_value=9999999999):
            self.assertEqual(self.store.snapshot()["sales"][0]["state"],"EXPIRED")
        self.assertEqual(self.store.decide("a",1,"approve")["state"],"EXPIRED")

    def test_password_gate(self):
        password="example-a-long-private-pass"
        with patch.dict(os.environ,{"RELAY_PASSWORD":password}):
            with TestClient(create_app(self.idx,self.store)) as c:
                self.assertEqual(c.get("/api/store").status_code,401)
                self.assertEqual(c.get("/api/store",auth=("demo",password)).status_code,200)

    def test_web_fails_closed(self):
        with patch.dict(os.environ,{"RELAY_WEB":"1","RELAY_PASSWORD":""}):
            with self.assertRaises(RuntimeError):
                create_app(self.idx,self.store)

    def test_render_hostname_allows_password_protected_demo(self):
        password="example-a-long-private-pass"
        with patch.dict(os.environ,{
            "RELAY_WEB":"1", "RELAY_HOST":"", "RENDER_EXTERNAL_HOSTNAME":"relay-demo.onrender.com",
            "RELAY_PASSWORD":password,
        }):
            with TestClient(create_app(self.idx,self.store),base_url="https://relay-demo.onrender.com") as c:
                self.assertEqual(c.get("/api/store").status_code,401)
                self.assertEqual(c.get("/api/store",auth=("demo",password)).status_code,200)
