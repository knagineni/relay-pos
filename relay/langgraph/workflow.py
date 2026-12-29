"""Run the read-only copilot with bounded tools and persist its outcome."""

import asyncio
import logging
import time
from typing import TypedDict

from relay.mcp.client import tool_session
from relay.pos.store import uid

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
    if engine == "LangGraph":
        graph = StateGraph(State)
        for name, fn in (
            ("account_read", nodes.customer),
            ("products", nodes.products), ("promotions", nodes.promotions),
            ("inventory", nodes.inventory), ("pricing", nodes.pricing),
            ("knowledge", nodes.knowledge), ("verify", nodes.verify),
        ):
            graph.add_node(name, fn)
        graph.add_edge(START, "account_read")
        graph.add_conditional_edges("account_read", route, ["products", "knowledge"])
        graph.add_edge("products", "promotions")
        graph.add_edge("promotions", "inventory")
        graph.add_edge("inventory", "pricing")
        graph.add_edge("pricing", "verify")
        graph.add_edge("knowledge", "verify")
        graph.add_edge("verify", END)
        return await graph.compile().ainvoke(state, {"recursion_limit": 10})

    state.update(await nodes.customer(state))
    steps = (
        (nodes.products, nodes.promotions, nodes.inventory, nodes.pricing)
        if route(state) == "products" else (nodes.knowledge,)
    )
    for step in steps:
        state.update(await step(state))
    state.update(await nodes.verify(state))
    return state


async def assist(store, index, request: Request, force_plain=False, *, actor="preview", open_tools=None):
    started = time.time()
    begin = time.monotonic()
    logs = []
    engine = "LangGraph" if StateGraph and not force_plain else "Python preview"
    record = {
        "id": uid("RUN"),
        "account": request.account,
        "actor": actor,
        "question": request.question,
        "sale": request.sale,
        "engine": engine,
        "time": started,
        "workflow_version": 1,
        "trace": logs,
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
        logs.append({"node": node, "detail": detail, "ms": round(1000 * (time.monotonic() - begin))})

    def prior_run(account, run):
        previous = store.prior_run(account, run)
        if previous and previous.get("actor") == actor and started - previous["time"] <= CONTEXT_SECONDS:
            return previous
        return None

    attempts = 0
    call = None

    async def bounded_call(name, **kwargs):
        nonlocal attempts
        if call is None:
            raise RuntimeError("Copilot tool session has not started")
        for retry in range(2):
            if attempts >= MAX_TOOL_ATTEMPTS:
                raise RuntimeError("Copilot tool budget exhausted")
            attempts += 1
            try:
                async with asyncio.timeout(TOOL_TIMEOUT):
                    return await call(name, **kwargs)
            except TimeoutError:
                trace("Tool timeout", name)
                if retry:
                    raise

    try:
        async with asyncio.timeout(RUN_TIMEOUT):
            nodes = Nodes(request, bounded_call, trace, engine, prior_run)
            initial = await nodes.supervise({})
            if initial.get("reply"):
                output = {**initial, **await nodes.verify(initial)}
            else:
                session = open_tools(trace) if open_tools else tool_session(store, index, request.account, trace)
                async with session as call:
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
        trace("Run", record["status"])
        record["duration_ms"] = logs[-1]["ms"]
        record["tool_attempts"] = attempts
        store.trace(record)
    return record
