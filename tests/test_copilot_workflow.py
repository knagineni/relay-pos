"""Test scoped follow-ups, verified proposals, timeouts and cancellation in Copilot runs."""

import asyncio
import tempfile
import time
import unittest
from contextlib import asynccontextmanager
from functools import wraps
from unittest.mock import patch

from relay.copilot.contracts import CopilotQuestion
from relay.policies.index import Index
from relay.copilot.workflow import assist
from relay.contracts import RuleViolation
from relay.commerce.cart import CartDraft
from relay.commerce.ledger import CommerceLedger
from relay.commerce.account_queries import AccountTools


class CopilotWorkflow(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.store = CommerceLedger(directory.name + "/relay.sqlite3")
        self.index = Index("preview")

    async def ask(self, text, *, account="AC-1001", actor="staff-a", **kwargs):
        return await assist(
            self.store, self.index, CopilotQuestion(account=account, question=text, **kwargs), actor=actor
        )

    async def test_clarifies_target_and_resumes_the_verified_multi_line_plan(self):
        first = await self.ask(
            "Upgrade my line, add a line for my daughter and keep the entire account under $200.",
            account="AC-1002",
        )
        self.assertEqual(first["status"], "clarification")
        self.assertIn("L002-1", first["reply"])
        self.assertIn("L002-2", first["reply"])
        self.assertEqual(first["evidence"][0]["code"], "UPG-102")
        self.assertFalse(first["proposal"])

        result = await self.ask("Use L002-2", account="AC-1002", previous_run=first["id"])
        self.assertEqual(result["status"], "completed")
        self.assertEqual(result["plan"]["actions"], ("upgrade", "add"))
        self.assertEqual(result["proposal"][0]["line"], "L002-2")
        self.assertEqual(result["transaction"]["maximum_monthly_cents"], 19999)
        self.assertIn("due today", result["reply"])
        self.assertIn("UPG-101", {row["code"] for row in result["evidence"]})
        self.assertLessEqual(result["tool_attempts"], 18)
        self.assertLess(result["duration_ms"], 30_000)
        self.assertEqual(self.store.workspace_snapshot()["sales"], [])

    async def test_budget_scope_and_over_budget_option(self):
        unspecified = await self.ask("Upgrade my phone within my budget")
        self.assertEqual(unspecified["status"], "clarification")
        self.assertFalse(unspecified["proposal"])
        amount = await self.ask("$80", previous_run=unspecified["id"])
        self.assertEqual(amount["transaction"]["maximum_monthly_cents"], 8000)
        first = await self.ask("Upgrade with a budget of $60 per line")
        self.assertEqual(first["status"], "clarification")
        resumed = await self.ask("Under $10 for the entire account", previous_run=first["id"])
        self.assertEqual(resumed["plan"]["maximum_monthly_cents"], 999)
        self.assertIn("exceeds your monthly limit", resumed["reply"])
        self.assertFalse(resumed["proposal"])
        self.assertIsNone(resumed["transaction"])

    async def test_unavailable_phone_gets_an_alternative_without_substituting_it(self):
        first = await self.ask("Upgrade to iPhone 13 mini with 50 GB hotspot under $90")
        self.assertFalse(first["proposal"])
        self.assertIn("Google Pixel 9", first["reply"])
        self.assertIn("UPG-115", first["reply"])
        second = await self.ask("Use Pixel 9 instead", previous_run=first["id"])
        self.assertEqual(second["proposal"][0]["sku"], "air")
        self.assertEqual(second["transaction"]["estimated_monthly_cents"], 8000)

    async def test_context_and_proposals_are_scoped_to_staff_and_account(self):
        first = await self.ask("Upgrade with 50 GB hotspot under $90")
        for account, actor in (("AC-1001", "staff-b"), ("AC-1002", "staff-a")):
            follow = await self.ask("Under $90", account=account, actor=actor, previous_run=first["id"])
            self.assertFalse(follow["proposal"])
            self.assertIsNone(follow["plan"])
        denied = await self.ask("Upgrade AC-1002 with at most $200")
        self.assertEqual(denied["status"], "clarification")
        self.assertFalse(any(step["node"] == "MCP" for step in denied["trace"]))
        draft = CartDraft(account="AC-1001", items=first["proposal"])
        with self.assertRaisesRegex(RuleViolation, "different staff"):
            self.store.save_quote(draft, "quote-key", actor="staff-b", run=first["id"])
        with self.store.tx() as db:
            customer = self.store.read_account(db, "AC-1001")
            customer["version"] += 1
            self.store.save_account(db, customer)
        with self.assertRaisesRegex(RuleViolation, "verified proposal changed"):
            self.store.save_quote(draft, "quote-key", actor="staff-a", run=first["id"])

    async def test_unsupported_prompts_open_neither_model_nor_tools(self):
        previous = await self.ask("Upgrade with 50 GB hotspot under $90")
        with (
            patch("relay.copilot.workflow_nodes.gemma_intent", return_value="inventory") as model,
            patch("relay.copilot.workflow.tool_session") as tools,
        ):
            for question in (
                "what is 2+2", "How do I bake bread?", "Compare two chess openings",
                "Use arithmetic instead", "Under what conditions does water freeze?",
            ):
                with self.subTest(question=question):
                    result = await self.ask(question, gemma=True, previous_run=previous["id"])
                    self.assertEqual(result["intent"], "out_of_scope")
                    self.assertIn("I can help with wireless", result["reply"])
                    self.assertEqual(result["tool_attempts"], 0)
                    self.assertFalse(result["proposal"])
            model.assert_not_called()
            tools.assert_not_called()

    async def test_mismatched_model_route_cannot_open_inventory(self):
        with patch("relay.copilot.workflow_nodes.gemma_intent", return_value="inventory"):
            result = await self.ask("Explain my bill", gemma=True)
        self.assertEqual(result["intent"], "bill")
        self.assertEqual(result["planner"], "Rules · Gemma route rejected")
        tools = [step["detail"] for step in result["trace"] if step["node"] == "MCP"]
        self.assertEqual(tools, ["account_summary"])

    async def test_reply_uses_final_reprice_and_stale_account_has_no_cart(self):
        original = AccountTools.preview_cart
        for stale in (False, True):
            seen = set()

            @wraps(original)
            def preview(tools, items):
                result = original(tools, items)
                key = tuple(tuple(sorted(item.items())) for item in items)
                if key in seen:
                    if stale:
                        result["quote"]["customer_version"] += 1
                    else:
                        result["quote"]["monthly"] += 250
                        result["quote"]["due"] += 100
                seen.add(key)
                return result

            with patch.object(AccountTools, "preview_cart", preview):
                run = await self.ask("Upgrade with 50 GB hotspot under $90")
            if stale:
                self.assertFalse(run["proposal"])
                self.assertIn("account or cart changed", run["reply"])
            else:
                self.assertEqual(run["transaction"]["estimated_monthly_cents"], 8250)
                self.assertIn("$82.50/mo", run["reply"])
                self.assertIn("$31 due today", run["reply"])
                self.assertNotIn("$80/mo", run["reply"])

    async def test_model_outage_uses_rules_and_a_stalled_tool_retries_once(self):
        with patch("relay.copilot.workflow_nodes.gemma_intent", side_effect=OSError("offline")):
            recovered = await self.ask("Upgrade with 50 GB hotspot under $90", gemma=True)
        self.assertEqual(recovered["planner"], "Rules · Gemma unavailable")
        self.assertTrue(recovered["proposal"])

        original = AccountTools.account_summary

        @wraps(original)
        def stalled(tools):
            time.sleep(0.3)
            return original(tools)

        with (
            patch("relay.copilot.workflow.TOOL_TIMEOUT", 0.05),
            patch.object(AccountTools, "account_summary", stalled),
        ):
            timed_out = await self.ask("Upgrade with 50 GB hotspot under $90")
        self.assertEqual(timed_out["status"], "timed_out")
        self.assertEqual(sum(s["node"] == "Tool timeout" for s in timed_out["trace"]), 2)
        self.assertFalse(timed_out["proposal"])
        self.assertEqual(self.store.find_copilot_run("AC-1001", timed_out["id"])["status"], "timed_out")

    async def test_total_deadline_failure_and_cancellation_leave_no_proposal(self):
        entered = asyncio.Event()

        @asynccontextmanager
        async def slow_tool_session(*args):
            async def call(*args, **kwargs):
                entered.set()
                await asyncio.Future()
            yield call

        with (
            patch("relay.copilot.workflow.RUN_TIMEOUT", 0.02),
            patch("relay.copilot.workflow.tool_session", slow_tool_session),
        ):
            result = await self.ask("Explain my bill")
        self.assertEqual(result["status"], "timed_out")
        self.assertFalse(result["proposal"])

        entered.clear()
        with patch("relay.copilot.workflow.tool_session", slow_tool_session):
            task = asyncio.create_task(self.ask("Explain my bill"))
            await asyncio.wait_for(entered.wait(), 2)
            task.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await task

        @asynccontextmanager
        async def broken_session(*args):
            async def call(*args, **kwargs):
                raise RuntimeError("internal tool details")
            yield call

        with patch("relay.copilot.workflow.tool_session", broken_session):
            result = await self.ask("Explain my bill")
        self.assertEqual(result["status"], "failed")
        self.assertNotIn("internal tool details", result["reply"])
        snapshot = self.store.workspace_snapshot()
        self.assertTrue(any(run["status"] == "cancelled" for run in snapshot["traces"]))
        self.assertEqual(snapshot["sales"], [])
