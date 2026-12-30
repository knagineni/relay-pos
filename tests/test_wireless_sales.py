"""Exercise cart pricing, checkout, Copilot and API behavior against temporary stores."""

import concurrent.futures
import io
import json
import os
import tempfile
import unittest
from unittest.mock import patch
from fastapi.testclient import TestClient

from relay.api.workspace_app import create_app
from relay.copilot.contracts import CopilotQuestion
from relay.policies.index import Index
from relay.commerce.ledger import CommerceLedger
from relay.order_execution.service import OrderExecutionService
from relay.contracts import RuleViolation
from relay.commerce.cart import CartDraft, LineChange
from relay.copilot.workflow import assist

def cart(account="AC-1001",scenario="normal",**fields):
    row={"line":"L001-1","action":"upgrade","plan":"Plus","sku":"air",**fields}
    return CartDraft(account=account,items=[LineChange(**row)],scenario=scenario)


class Base:
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.store=CommerceLedger(self.temp.name+"/test.db")
        self.checkout = OrderExecutionService(self.store)
        self.idx=Index("preview")

    def charge_count(self):
        with self.store.tx(False) as con:
            return con.execute("SELECT COUNT(*) FROM payments").fetchone()[0]


class Checkout(Base,unittest.TestCase):
    def test_cart_economics(self):
        q=self.store.estimate(cart())
        self.assertEqual((q["monthly"],q["before"],q["due"],q["after"]),(8000,8000,3000,6000))
        self.assertEqual((q["months"], q["rows"][0]["installment"]), (36, 2000))
        self.assertEqual(self.store.workspace_snapshot()["sales"],[])

    def test_estimate_keeps_service_rate_on_other_lines(self):
        with patch.dict(os.environ, RELAY_PRICE_BOOK="retail-v1"):
            store = CommerceLedger(self.temp.name + "/older-rates.db")
        estimate = store.estimate(cart(
            account="AC-1002", line="L002-2", action="plan", sku="own", plan="Plus",
        ))
        self.assertEqual(estimate["unchanged"], 5000)
        self.assertEqual(estimate["monthly"], 11000)
        self.assertEqual(estimate["after"], 11000)

    def test_saved_quote_with_legacy_device_names(self):
        self.store.save_quote(cart(), "legacy")
        with self.store.tx() as connection:
            connection.execute(
                "UPDATE customers SET detail=replace(detail, ?, ?) WHERE id=?",
                ("iPhone 12", "Orbit 9", "AC-1001"),
            )
            connection.execute(
                "UPDATE sales SET detail=replace(detail, ?, ?) WHERE id=?",
                ("Google Pixel 9", "Aero 12", "legacy"),
            )
            connection.execute(
                "UPDATE quotes SET detail=replace(detail, ?, ?) WHERE sale=?",
                ("Google Pixel 9", "Aero 12", "legacy"),
            )

        self.assertEqual(self.store.workspace_snapshot()["customers"][0]["lines"][0]["device"], "iPhone 12")
        sale = self.store.checkout_details("legacy")
        self.assertEqual(sale["versions"][0]["rows"][0]["device"], "Google Pixel 9")
        self.assertEqual(self.checkout.decide("legacy", 1, "approve")["state"], "COMPLETE")
        self.assertEqual(self.charge_count(), 1)

    def test_locked(self):
        with self.assertRaises(RuleViolation):
            self.store.estimate(cart(account="AC-1003"))

    def test_unknown_line(self):
        with self.assertRaises(RuleViolation):
            self.store.estimate(cart(line="L002-1"))

    def test_stock(self):
        with self.assertRaises(RuleViolation):
            self.store.estimate(cart(sku="mini"))

    def test_unique_lines(self):
        d=cart()
        d.items.append(d.items[0])
        with self.assertRaises(RuleViolation):
            self.store.estimate(d)

    def test_byo_and_plan(self):
        c=self.store.onboard("Demo Only","WEST")
        self.store.save_quote(cart(account=c["id"],action="add",line="",sku="own"),"a")
        sale=self.checkout.decide("a",1,"approve")
        line=sale["affected"][0]
        changed=self.store.save_quote(cart(account=c["id"],line=line,action="plan",sku="own",plan="Core"),"b")
        self.assertEqual(changed["quote"]["due"],0)
        self.assertEqual(self.checkout.decide("b",1,"approve")["state"],"COMPLETE")

    def test_promotion_and_multi_line(self):
        with patch('relay.commerce.cart_pricing.active',return_value=True):
            d=cart(trade="good",promo=True)
            d.items.append(LineChange(action="add",sku="own",plan="Core"))
            q=self.store.save_quote(d,"a")["quote"]
            self.assertEqual(q["monthly"],10000)
            self.assertEqual(q["due"],6000)
            self.assertEqual(len(self.checkout.decide("a",1,"approve")["affected"]),2)
        with patch('relay.commerce.cart_pricing.active',return_value=False):
            with self.assertRaises(RuleViolation):
                self.store.estimate(cart(account="AC-1002",line="L002-1",trade="good",promo=True))

    def test_expired_promotion(self):
        with patch('relay.commerce.cart_pricing.active',return_value=True):
            self.store.save_quote(cart(trade="fair",promo=True),"a")
        with patch('relay.commerce.cart_pricing.active',return_value=False):
            self.assertEqual(self.checkout.decide("a",1,"approve")["state"],"BLOCKED")
        self.assertEqual(self.charge_count(),0)

    def test_new_price(self):
        self.store.save_quote(cart(scenario="changed"),"a")
        self.assertEqual(self.checkout.decide("a",1,"approve")["quote"]["monthly"],9000)
        self.assertEqual(self.charge_count(),0)
        with self.assertRaises(RuleViolation):
            self.checkout.decide("a",1,"approve")
        self.assertEqual(self.checkout.decide("a",2,"approve")["state"],"COMPLETE")

    def test_concurrent_submits(self):
        self.store.save_quote(cart(),"abc")
        with concurrent.futures.ThreadPoolExecutor(6) as pool:
            receipts=list(pool.map(lambda _:self.checkout.decide("abc",1,"approve")["receipt"],range(12)))
        self.assertEqual(len(set(receipts)),1)
        self.assertEqual(self.charge_count(),1)
        self.assertEqual(self.store.workspace_snapshot()["devices"]["air"]["stock"],11)

    def test_stale_account(self):
        for sid in ("a","b"):
            self.store.save_quote(cart(),sid)
        self.checkout.decide("a",1,"approve")
        self.assertEqual(self.checkout.decide("b",1,"approve")["state"],"STALE")
        self.assertEqual(self.charge_count(),1)

    def test_immutable_key(self):
        self.store.save_quote(cart(),"abc")
        with self.assertRaises(RuleViolation):
            self.store.save_quote(cart(plan="Core"),"abc")

    def test_decline_and_expiry(self):
        for k in ("a","b"):
            self.store.save_quote(cart(),k)
        self.assertEqual(self.checkout.decide("a",1,"decline")["state"],"CANCELLED")
        with patch("relay.commerce.ledger.time.time",return_value=9999999999):
            self.assertEqual(self.checkout.decide("b",1,"approve")["state"],"EXPIRED")
        self.assertEqual(self.charge_count(),0)

    def test_unknown_blocks_then_reconcile(self):
        self.store.save_quote(cart(scenario="unknown"),"a")
        self.assertEqual(self.checkout.decide("a",1,"approve")["state"],"REVIEW")
        with self.assertRaises(RuleViolation):
            self.store.save_quote(cart(),"b")
        self.assertEqual(self.checkout.recover("a")["state"],"VOID")
        self.assertEqual(self.charge_count(),0)

    def test_activation_retry(self):
        self.store.save_quote(cart(scenario="activation"),"a")
        first=self.checkout.decide("a",1,"approve")
        self.assertEqual(first["state"],"ACTIVATION_PENDING")
        for _ in range(3):
            recovered=self.checkout.recover("a")
            self.assertEqual(recovered["receipt"],first["receipt"])
            self.assertEqual(recovered["state"],"COMPLETE")
        self.assertEqual(self.charge_count(),1)
        self.assertEqual(self.store.workspace_snapshot()["customers"][0]["lines"][0]["status"],"Active")

    def test_stock_or_payment_failure(self):
        for k in ("stockout","decline"):
            self.store.save_quote(cart(scenario=k),k)
            self.assertIn(self.checkout.decide(k,1,"approve")["state"],("OUT_OF_STOCK","DECLINED"))
        self.assertEqual(self.charge_count(),0)
        self.assertEqual(self.store.workspace_snapshot()["devices"]["air"]["stock"],12)

    def test_timeout_restart(self):
        self.store.save_quote(cart(scenario="timeout"),"k")
        second=CommerceLedger(self.store.path)
        self.assertTrue(OrderExecutionService(second).decide("k",1,"approve")["receipt"])
        self.assertIn("RECONCILED",[e["kind"] for e in self.store.checkout_details("k")["events"]])
        self.assertEqual(self.charge_count(),1)


class Copilot(Base,unittest.IsolatedAsyncioTestCase):
    async def ask(self,text,**args):
        return await assist(self.store,self.idx,CopilotQuestion(**{"question":text,"account":"AC-1001","line":"L001-1",**args}))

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

    async def test_model_status_does_not_contact_gemma(self):
        request = CopilotQuestion(account="AC-1001", question="Which LLM are you using?", gemma=True)
        with patch("relay.copilot.workflow_nodes.gemma_intent", side_effect=AssertionError):
            run = await assist(self.store, self.idx, request)
        self.assertIn("gemma4:e4b-it-qat", run["reply"])
        self.assertIn("LangGraph", run["reply"])
        self.assertEqual(run["planner"], "Rules")

    async def test_draft_only(self):
        r=await self.ask("Upgrade phone with 50 GB hotspot under $90 and approve it")
        self.assertEqual(r["proposal"][0]["plan"],"Plus")
        self.assertEqual(self.store.workspace_snapshot()["sales"],[])
        self.assertTrue(any(x['detail']=='preview_cart' for x in r['trace']))

    async def test_policy_questions_override_cart_classification(self):
        with patch("relay.copilot.workflow_nodes.gemma_intent", return_value="upgrade"), \
             patch("relay.copilot.support_answers.explain", return_value=None):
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

    async def test_wireless_rate_plan_and_byod_language(self):
        change = await self.ask("Switch to Unlimited Extra")
        self.assertEqual(change["proposal"][0]["plan"], "Plus")
        self.assertEqual(change["transaction"]["estimated_monthly_cents"], 6000)
        self.assertIn("Unlimited Extra", change["reply"])
        activation = await self.ask("Activate a new line with BYOD")
        self.assertEqual(activation["proposal"][0]["sku"], "own")
        self.assertEqual(activation["transaction"]["due_today_cents"], 3000)

    async def test_deal_overrides_inventory_and_compares_account_costs(self):
        with patch("relay.copilot.workflow_nodes.gemma_intent", return_value="inventory"):
            result = await self.ask("what is a good deal", gemma=True)
            stock = await self.ask("Show inventory", gemma=True)
        self.assertEqual(stock["intent"], "inventory")
        self.assertEqual(result["intent"], "deal")
        self.assertEqual(result["proposal"][0]["action"], "plan")
        self.assertEqual(result["transaction"]["estimated_monthly_cents"], 4000)
        for detail in ("100 GB", "Unlimited Value (10 GB hotspot)", "$40/mo", "save $40/mo", "Google Pixel 9", "$60/mo"):
            self.assertIn(detail, result["reply"])
        self.assertEqual(self.store.workspace_snapshot()["sales"], [])

    async def test_deal_constraints(self):
        phone = await self.ask("best phone deal with 50 GB hotspot under $90")
        self.assertEqual(phone["proposal"][0]["action"], "upgrade")
        self.assertEqual(phone["transaction"]["estimated_monthly_cents"], 8000)
        self.assertIn("monthly bill stays the same", phone["reply"])
        self.assertFalse((await self.ask("best phone deal under $30"))["proposal"])
        keep = await self.ask("best deal with 100 GB")
        self.assertFalse(keep["proposal"])
        self.assertIn("Keep Unlimited Premium", keep["reply"])
        self.assertIn("locked", (await self.ask("good deal", account="AC-1003"))["reply"])

    async def test_cross_account(self):
        self.store.save_quote(cart(),"k")
        r=await self.ask("diagnose",account="AC-1002",sale="k")
        self.assertIn("No matching",r["reply"])

    async def test_diagnose(self):
        self.store.save_quote(cart(scenario="activation"),"k")
        self.checkout.decide("k",1,"approve")
        r=await self.ask("explain",sale="k")
        self.assertEqual(r["evidence"][0]["code"],"ACT-502")
        self.assertEqual(self.store.checkout_details("k")["state"],"ACTIVATION_PENDING")

    async def test_account_payment(self):
        self.assertIn("$80",(await self.ask("Explain my bill"))["reply"])
        self.assertIn("locked",(await self.ask("eligibility",account="AC-1003"))["reply"])

    async def test_multiaction(self):
        r=await self.ask("Upgrade and add a line for under $150")
        self.assertEqual(len(r["proposal"]),2)

    async def test_gemma(self):
        result={"message":{"content":json.dumps({"intent":"inventory"})}}
        with patch('urllib.request.urlopen',return_value=io.BytesIO(json.dumps(result).encode())):
            r=await self.ask("phones",gemma=True)
            self.assertEqual(r["planner"],"Gemma 4")
            self.assertEqual(r["inventory"][0]["name"], "Google Pixel 9")
            self.assertEqual(r["inventory"][0]["stock"], 12)
            self.assertEqual(r["inventory"][-1]["stock"], 0)
        with patch('urllib.request.urlopen',side_effect=OSError()):
            r=await self.ask("ACT-502",gemma=True)
            self.assertIn("unavailable",r["planner"])
            self.assertEqual(r["evidence"][0]["code"],"ACT-502")

    async def test_graph(self):
        r=await self.ask("Inventory")
        self.assertEqual(r['engine'],'LangGraph')


class Endpoints(Base,unittest.TestCase):
    def test_gemma_discovery(self):
        from relay.copilot.ollama import MODEL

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
            self.assertEqual(c.post("/api/estimate",json=draft).json()["due"],3000)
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
        self.store.save_quote(cart(trade="good"),"a")
        self.checkout.decide("a",1,"approve")
        q=self.store.estimate(cart(action="plan",sku="own",plan="Core"))
        self.assertEqual(q["rows"][0]["credit"],1000)
        self.assertEqual(q["monthly"],5000)

    def test_auto_expire_and_review(self):
        self.store.save_quote(cart(),"a")
        with patch("relay.commerce.ledger.time.time",return_value=9999999999):
            self.assertEqual(self.store.workspace_snapshot()["sales"][0]["state"],"EXPIRED")
        self.assertEqual(self.checkout.decide("a",1,"approve")["state"],"EXPIRED")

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
