"""Execute a read-only copilot run and persist its trace."""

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


class State(TypedDict, total=False):
    intent: str
    customer: dict
    reply: str
    transaction: dict
    proposal: list
    evidence: list
    planner: str
    catalog: dict


async def assist(store, index, request: Request, force_plain=False):
    run = uid("RUN")
    begin = time.perf_counter()
    logs = []

    def trace(node, detail):
        logs.append(
            {"node": node, "detail": detail, "ms": round(1000 * (time.perf_counter() - begin))}
        )

    account = request.account
    text = request.question
    engine = "LangGraph" if StateGraph and not force_plain else "Python preview"

    async with tool_session(store, index, account, trace) as call:
        nodes = Nodes(request, call, trace, engine, store.prior_run)
        steps = {
            "supervise": nodes.supervise,
            "account_read": nodes.customer,
            "products": nodes.products,
            "promotions": nodes.promotions,
            "inventory": nodes.inventory,
            "pricing": nodes.pricing,
            "knowledge": nodes.knowledge,
            "verify": nodes.verify,
        }
        if engine == "LangGraph":
            g = StateGraph(State)
            for k, fn in steps.items():
                g.add_node(k, fn)
            g.add_edge(START, "supervise")
            g.add_conditional_edges(
                "supervise", lambda s: "verify" if s.get("reply") else "account_read",
                ["verify", "account_read"],
            )
            g.add_conditional_edges(
                "account_read", route, {"products": "products", "knowledge": "knowledge"}
            )
            g.add_edge("products", "promotions")
            g.add_edge("promotions", "inventory")
            g.add_edge("inventory", "pricing")
            g.add_edge("pricing", "verify")
            g.add_edge("knowledge", "verify")
            g.add_edge("verify", END)
            output = await g.compile().ainvoke({"reply": ""}, {"recursion_limit": 10})
        else:
            output = await nodes.supervise({})
            if not output.get("reply"):
                output.update(await nodes.customer(output))
                for fn in (
                    (nodes.products, nodes.promotions, nodes.inventory, nodes.pricing)
                    if route(output) == "products"
                    else (nodes.knowledge,)
                ):
                    output.update(await fn(output))
            output.update(await nodes.verify(output))
    record = {
        "id": run,
        "account": account,
        "question": text,
        "sale": request.sale,
        "engine": engine,
        "time": time.time(),
        "trace": logs,
        **{
            k: output.get(k)
            for k in ("planner", "intent", "reply", "evidence", "proposal", "transaction")
        },
    }
    store.trace(record)
    return record
