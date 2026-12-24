"""LangGraph StateGraph — Indi customer order flow."""
from __future__ import annotations
from langgraph.graph import StateGraph, END

from state import OrderState
from nodes import (
    guardrails_input_node,
    parse_order_node,
    get_customer_location_node,
    discover_stores_node,
    match_products_rag_node,
    build_response_node,
    guardrails_output_node,
)


# ── Edge condition functions ──────────────────────────────────
def _skip_or_continue(state: OrderState) -> str:
    return "guardrails_output" if state.get("skip_to_response") else "continue"


def _location_router(state: OrderState) -> str:
    if state.get("skip_to_response") or not state.get("location_confirmed"):
        return "guardrails_output"
    return "discover_stores"


def _stores_router(state: OrderState) -> str:
    if state.get("skip_to_response") or not state.get("nearby_stores"):
        return "guardrails_output"
    return "match_products"


# ── Graph builder ─────────────────────────────────────────────
def build_order_graph():
    g = StateGraph(OrderState)

    g.add_node("guardrails_input",  guardrails_input_node)
    g.add_node("parse_order",       parse_order_node)
    g.add_node("get_location",      get_customer_location_node)
    g.add_node("discover_stores",   discover_stores_node)
    g.add_node("match_products",    match_products_rag_node)
    g.add_node("build_response",    build_response_node)
    g.add_node("guardrails_output", guardrails_output_node)

    g.set_entry_point("guardrails_input")

    g.add_conditional_edges(
        "guardrails_input", _skip_or_continue,
        {"guardrails_output": "guardrails_output", "continue": "parse_order"},
    )
    g.add_edge("parse_order", "get_location")
    g.add_conditional_edges(
        "get_location", _location_router,
        {"guardrails_output": "guardrails_output", "discover_stores": "discover_stores"},
    )
    g.add_conditional_edges(
        "discover_stores", _stores_router,
        {"guardrails_output": "guardrails_output", "match_products": "match_products"},
    )
    g.add_edge("match_products",    "build_response")
    g.add_edge("build_response",    "guardrails_output")
    g.add_edge("guardrails_output", END)

    return g.compile()


# Singleton compiled graph (imported by main.py)
order_graph = build_order_graph()
