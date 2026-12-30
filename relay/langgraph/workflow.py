"""Run the read-only copilot with bounded tools and persist its outcome."""

import asyncio
import logging
import time
from itertools import pairwise
from typing import TypedDict

from relay.mcp.client import tool_session
from relay.pos.models import new_reference

from .nodes import Nodes, Request
from .routing import route

try:
    from langgraph.graph import END, START, StateGraph
except ModuleNotFoundError as exc:
    if exc.name != "langgraph":
        raise
    StateGraph = None

RUN_TIMEOUT = 30
TOOL_TIMEOUT = 2.5
MAX_TOOL_ATTEMPTS = 18
CONTEXT_SECONDS = 600


class State(TypedDict, total=False):
    intent: str
    customer: dict
    reply: str
    transaction: dict
    proposal: list
    evidence: list
    inventory: list
    planner: str
    catalog: dict
    plan: dict
    alternative: list | None
    over_budget: list
    suggested_cart: list
    compared_monthly: int


async def execute(nodes, engine, state):
    """Run one set of named steps in either engine."""
    account_read = ("account_read", nodes.customer)
    verify = ("verify", nodes.verify)
    branches = {
        "products": (
            ("products", nodes.products),
            ("promotions", nodes.promotions),
            ("inventory", nodes.inventory),
            ("pricing", nodes.pricing),
        ),
        "knowledge": (("knowledge", nodes.knowledge),),
    }

    if engine == "LangGraph":
        graph = StateGraph(State)
        graph.add_node(*account_read)
        graph.add_node(*verify)
        graph.add_edge(START, account_read[0])
        graph.add_conditional_edges(account_read[0], route, list(branches))
        for branch in branches.values():
            for name, handler in branch:
                graph.add_node(name, handler)
            for previous, following in pairwise((*branch, verify)):
                graph.add_edge(previous[0], following[0])
        graph.add_edge(verify[0], END)
        return await graph.compile().ainvoke(state, {"recursion_limit": 10})

    state.update(await nodes.customer(state))
    for _, handler in branches[route(state)]:
        state.update(await handler(state))
    state.update(await nodes.verify(state))
    return state


class ToolBudget:
    """Count attempts for one run, including its single retry for each timeout."""

    def __init__(self, trace):
        self.trace = trace
        self.attempts = 0
        self.call = None

    async def invoke(self, name, **kwargs):
        if self.call is None:
            raise RuntimeError("Copilot tool session has not started")
        for attempt in range(2):
            if self.attempts >= MAX_TOOL_ATTEMPTS:
                raise RuntimeError("Copilot tool budget exhausted")
            self.attempts += 1
            try:
                async with asyncio.timeout(TOOL_TIMEOUT):
                    return await self.call(name, **kwargs)
            except TimeoutError:
                self.trace("Tool timeout", name)
                if attempt == 1:
                    raise


async def assist(store, index, request: Request, force_plain=False, *, actor="preview", open_tools=None):
    started_at = time.time()
    started_clock = time.monotonic()
    events = []
    engine = "LangGraph" if StateGraph and not force_plain else "Python preview"
    record = {
        "id": new_reference("RUN"),
        "account": request.account,
        "actor": actor,
        "question": request.question,
        "sale": request.sale,
        "engine": engine,
        "time": started_at,
        "workflow_version": 1,
        "trace": events,
        "status": "failed",
        "planner": "Unavailable",
        "intent": None,
        "proposal": None,
        "transaction": None,
        "evidence": None,
        "plan": None,
        "reply": "Copilot could not finish this request. Try again or continue with manual checkout.",
    }

    def trace(node, detail):
        elapsed_ms = round(1000 * (time.monotonic() - started_clock))
        events.append({"node": node, "detail": detail, "ms": elapsed_ms})

    def prior_run(account, run):
        previous = store.prior_run(account, run)
        if previous and previous.get("actor") == actor and started_at - previous["time"] <= CONTEXT_SECONDS:
            return previous
        return None

    budget = ToolBudget(trace)
    nodes = Nodes(request, budget.invoke, trace, engine, prior_run)
    try:
        async with asyncio.timeout(RUN_TIMEOUT):
            # Some requests can be answered before opening account-scoped tools.
            initial = await nodes.supervise()
            if initial.get("reply"):
                output = {**initial, **await nodes.verify(initial)}
            else:
                session = (
                    open_tools(trace) if open_tools else tool_session(store, index, request.account, trace)
                )
                async with session as call:
                    budget.call = call
                    output = await execute(nodes, engine, initial)
        record.update({key: output.get(key) for key in (
            "planner", "intent", "reply", "evidence", "inventory", "proposal", "transaction", "plan"
        )})
        record["status"] = "clarification" if record["intent"] == "clarify" else "completed"
    except asyncio.CancelledError:
        record["status"] = "cancelled"
        record["reply"] = "Copilot request was cancelled."
        raise
    except Exception as exc:
        timed_out = isinstance(exc, TimeoutError) or (
            isinstance(exc, ExceptionGroup) and exc.split(TimeoutError)[1] is None
        )
        if timed_out:
            record["status"] = "timed_out"
            record["reply"] = "Copilot timed out. Try again or continue with manual checkout."
        else:
            logging.getLogger(__name__).warning(
                "Copilot run %s failed (%s)", record["id"], type(exc).__name__,
            )
    finally:
        # Persist outcomes even on cancellation so Activity can show what happened.
        trace("Run", record["status"])
        record["duration_ms"] = events[-1]["ms"]
        record["tool_attempts"] = budget.attempts
        store.trace(record)
    return record
