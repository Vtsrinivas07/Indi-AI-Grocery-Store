"""
LangGraph node functions for the Indi customer order flow.

Pipeline:
  guardrails_input → parse_order → get_location
      → discover_stores → match_products_rag
      → build_response → guardrails_output
"""
from __future__ import annotations
import json
import os
from typing import Any

import asyncpg
from langchain_core.messages import HumanMessage, SystemMessage
from langchain_openai import ChatOpenAI

from guardrails_config import validate_input, validate_output
from embeddings import get_embedding_service
from state import OrderState

# ── Lazy shared resources ─────────────────────────────────────
_llm: ChatOpenAI | None = None
_pool: asyncpg.Pool | None = None


def _get_llm() -> ChatOpenAI:
    global _llm
    if _llm is None:
        _llm = ChatOpenAI(model="gpt-4o-mini", temperature=0, max_tokens=512)
    return _llm


async def _get_pool() -> asyncpg.Pool:
    global _pool
    if _pool is None:
        _pool = await asyncpg.create_pool(
            os.environ["POSTGRES_URL"], min_size=2, max_size=10
        )
    return _pool


# ── NODE 1: Guardrails input ──────────────────────────────────
def guardrails_input_node(state: OrderState) -> dict[str, Any]:
    """Validate the incoming message before we spend LLM tokens on it."""
    is_safe, reason = validate_input(state["raw_message"])
    if not is_safe:
        return {
            "is_safe_input": False,
            "skip_to_response": True,
            "response_text": (
                "Hi! I'm Indi 🛒  I help you order groceries from local stores. "
                "Just send me your grocery list and I'll find the best options near you!"
            ),
        }
    return {"is_safe_input": True, "skip_to_response": False}


# ── NODE 2: Parse order ───────────────────────────────────────
def parse_order_node(state: OrderState) -> dict[str, Any]:
    """
    Use GPT-4o-mini to extract structured items from the raw message.
    Supports English, Hindi, Telugu, Tamil grocery vocabulary.
    Falls back to treating the whole message as one unnamed item.
    """
    llm = _get_llm()
    msg = state["raw_message"]

    system = """You are a multilingual grocery list parser for India.
Extract ALL grocery items from the user message.
Return ONLY valid JSON — no markdown, no extra text:
{"lang": "<English|Hindi|Telugu|Tamil|Other>", "items": [{"name": "<english_name>", "quantity": <number>, "unit": "<kg|g|litre|ml|piece|pack|dozen|bunch>"}]}

Rules:
- Translate item names to English.
- If quantity unclear, use 1.
- If unit unclear, infer: liquids→litre, grains→kg, produce→kg, eggs→dozen.

Examples:
"2kg tamatar, aadha kilo pyaz" → {"lang":"Hindi","items":[{"name":"tomatoes","quantity":2,"unit":"kg"},{"name":"onions","quantity":0.5,"unit":"kg"}]}
"rendu kilo tomato, oka litre palu" → {"lang":"Telugu","items":[{"name":"tomatoes","quantity":2,"unit":"kg"},{"name":"milk","quantity":1,"unit":"litre"}]}
"""

    resp = llm.invoke([SystemMessage(content=system), HumanMessage(content=msg)])

    try:
        data = json.loads(resp.content.strip())
        items = data.get("items", [])
        lang = data.get("lang", "English")
    except (json.JSONDecodeError, AttributeError):
        items = [{"name": msg.strip(), "quantity": 1, "unit": "piece"}]
        lang = "English"

    return {
        "parsed_items": items,
        "detected_language": lang,
        "messages": [HumanMessage(content=f"Parsed {len(items)} item(s): {[i['name'] for i in items]}")],
    }


# ── NODE 3: Get customer location ─────────────────────────────
async def get_customer_location_node(state: OrderState) -> dict[str, Any]:
    """
    Look up the customer's saved location from PostgreSQL.
    If not set, ask them to share their area and pause the flow.
    """
    pool = await _get_pool()
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            "SELECT lat, lng, address FROM customers WHERE phone = $1",
            state["customer_phone"],
        )

    if row and row["lat"] is not None:
        return {
            "customer_lat": row["lat"],
            "customer_lng": row["lng"],
            "customer_address": row["address"],
            "location_confirmed": True,
        }

    # Location may have been set during this session (e.g. geocoded earlier)
    ctx = state.get("session_context") or {}
    if ctx.get("lat") and ctx.get("lng"):
        return {
            "customer_lat": float(ctx["lat"]),
            "customer_lng": float(ctx["lng"]),
            "customer_address": ctx.get("address", ""),
            "location_confirmed": True,
        }

    # Ask for location → pause the flow
    return {
        "location_confirmed": False,
        "skip_to_response": True,
        "next_session_state": "awaiting_address",
        "response_text": (
            "📍 To find stores near you, please share your area or locality.\n"
            "Example: _Banjara Hills, Hyderabad_ or _Koramangala, Bangalore_"
        ),
    }


# ── NODE 4: Discover nearby stores (PostgreSQL + Haversine) ───
async def discover_stores_node(state: OrderState) -> dict[str, Any]:
    """Query PostgreSQL for active stores within their service radius."""
    lat = state["customer_lat"]
    lng = state["customer_lng"]

    pool = await _get_pool()
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            """
            SELECT store_id::text, store_name, min_order_amount,
                   service_radius_km, distance_km
            FROM (
                SELECT id AS store_id, name AS store_name,
                       min_order_amount, service_radius_km,
                       ROUND(CAST(
                           6371 * acos(
                               LEAST(1.0,
                                   cos(radians($1)) * cos(radians(lat)) *
                                   cos(radians(lng) - radians($2)) +
                                   sin(radians($1)) * sin(radians(lat))
                               )
                           ) AS numeric
                       ), 2) AS distance_km
                FROM stores
                WHERE is_active = true
                  AND lat IS NOT NULL AND lng IS NOT NULL
            ) sub
            WHERE distance_km <= service_radius_km
            ORDER BY distance_km
            LIMIT 5
            """,
            lat, lng,
        )

    if not rows:
        return {
            "nearby_stores": [],
            "skip_to_response": True,
            "response_text": (
                "😔 No Indi stores are serving your area yet.\n"
                "We're expanding soon — stay tuned! 🚀"
            ),
        }

    return {"nearby_stores": [dict(r) for r in rows]}


# ── NODE 5: RAG product matching (Pinecone) ───────────────────
def match_products_rag_node(state: OrderState) -> dict[str, Any]:
    """
    For each nearby store, embed each requested item and query the
    store's Pinecone namespace to find the closest matching product.
    """
    svc = get_embedding_service()
    items = state["parsed_items"]
    stores = state["nearby_stores"]
    store_matches = []

    for store in stores:
        store_id = store["store_id"]
        matched: list[dict] = []

        for item in items:
            hits = svc.search(store_id, item["name"], top_k=1)
            if hits:
                meta = hits[0]["metadata"]
                line = round(item["quantity"] * float(meta["price"]), 2)
                matched.append({
                    "requested": item["name"],
                    "quantity": item["quantity"],
                    "unit": item["unit"],
                    "matched_name": meta["name"],
                    "price": float(meta["price"]),
                    "product_unit": meta["unit"],
                    "available": bool(meta.get("stock_available", True)),
                    "line_total": line,
                })
            else:
                matched.append({
                    "requested": item["name"],
                    "quantity": item["quantity"],
                    "unit": item["unit"],
                    "matched_name": None,
                    "price": None,
                    "product_unit": None,
                    "available": False,
                    "line_total": 0.0,
                })

        basket = sum(p["line_total"] for p in matched if p["available"])
        store_matches.append({
            "store_id": store_id,
            "store_name": store["store_name"],
            "distance_km": float(store["distance_km"]),
            "min_order": store["min_order_amount"],
            "products": matched,
            "basket_total": round(basket, 2),
            "meets_minimum": basket >= store["min_order_amount"],
        })

    return {"store_matches": store_matches}


# ── NODE 6: Build WhatsApp response ───────────────────────────
def build_response_node(state: OrderState) -> dict[str, Any]:
    """Format the reply from store match results."""
    matches = state["store_matches"]
    if not matches:
        return {
            "response_text": "No matching products found. Try rephrasing your list.",
            "next_session_state": "idle",
        }

    lines = [f"🛒 Found *{len(matches)} store(s)* near you:\n"]
    for i, store in enumerate(matches, 1):
        icon = "✅" if store["meets_minimum"] else "⚠️"
        lines.append(f"*{i}. {store['store_name']}* {icon}  ({store['distance_km']} km away)")
        for p in store["products"]:
            if p["available"] and p["matched_name"]:
                lines.append(
                    f"   • {p['requested']}: ₹{p['price']}/{p['product_unit']}"
                    f"  × {p['quantity']} = *₹{p['line_total']}*"
                )
            else:
                lines.append(f"   • {p['requested']}: ❌ not available")
        total_line = f"   💰 Basket total: *₹{store['basket_total']}*"
        if not store["meets_minimum"]:
            total_line += f"  _(min order ₹{store['min_order']} — add more items)_"
        lines.append(total_line)
        lines.append("")

    lines.append("Reply with the store number to place your order (e.g. *1*) 👇")
    return {
        "response_text": "\n".join(lines),
        "next_session_state": "awaiting_store_selection",
    }


# ── NODE 7: Guardrails output ─────────────────────────────────
def guardrails_output_node(state: OrderState) -> dict[str, Any]:
    """Sanitise and enforce constraints on the outgoing response."""
    cleaned = validate_output(state.get("response_text", ""))
    return {"response_text": cleaned, "is_safe_output": True}
