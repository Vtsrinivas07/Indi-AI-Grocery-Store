"""
LangChain tools exposed to the LangGraph agent via Model Context Protocol (MCP).
Each @tool is callable by the AI backbone (GPT-4o-mini / Claude) during agentic
reasoning.  The tool list is passed to the LLM through bind_tools().
"""
from __future__ import annotations
import json
import os
from typing import Optional

import asyncpg
from langchain_core.tools import tool

from embeddings import get_embedding_service

_pool: Optional[asyncpg.Pool] = None


async def _get_pool() -> asyncpg.Pool:
    global _pool
    if _pool is None:
        _pool = await asyncpg.create_pool(
            os.environ["POSTGRES_URL"], min_size=2, max_size=10
        )
    return _pool


# ── MCP Tool 1: Nearby store search ──────────────────────────
@tool
async def search_nearby_stores(lat: float, lng: float, radius_km: float = 5.0) -> str:
    """Find active grocery stores within radius_km of (lat, lng).
    Returns JSON array: [{store_id, store_name, distance_km, min_order_amount}]"""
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
            ) AS sub
            WHERE distance_km <= LEAST(service_radius_km, $3)
            ORDER BY distance_km
            LIMIT 5
            """,
            lat, lng, radius_km,
        )
    return json.dumps([dict(r) for r in rows])


# ── MCP Tool 2: RAG product search ───────────────────────────
@tool
def search_products_rag(store_id: str, item_query: str) -> str:
    """Semantic search for a grocery item in a specific store's Pinecone namespace.
    Returns JSON: [{name, price, unit, stock_available}] or []"""
    svc = get_embedding_service()
    matches = svc.search(store_id, item_query, top_k=1)
    if not matches:
        return json.dumps([])
    return json.dumps([m["metadata"] for m in matches])


# ── MCP Tool 3: Session read ──────────────────────────────────
@tool
async def get_customer_session(phone: str) -> str:
    """Get the current WhatsApp conversation session for a customer.
    Returns JSON: {state, context}"""
    pool = await _get_pool()
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            "SELECT state, context::text FROM sessions WHERE phone = $1", phone
        )
    if row:
        return json.dumps({"state": row["state"], "context": json.loads(row["context"])})
    return json.dumps({"state": "idle", "context": {}})


# ── MCP Tool 4: Session write ─────────────────────────────────
@tool
async def update_customer_session(phone: str, state: str, context: str) -> str:
    """Upsert the conversation session for a customer.
    context must be a JSON string."""
    ctx = json.loads(context) if isinstance(context, str) else context
    pool = await _get_pool()
    async with pool.acquire() as conn:
        await conn.execute(
            """
            INSERT INTO sessions (phone, state, context, updated_at)
            VALUES ($1, $2, $3::jsonb, NOW())
            ON CONFLICT (phone) DO UPDATE
            SET state = EXCLUDED.state, context = EXCLUDED.context, updated_at = NOW()
            """,
            phone, state, json.dumps(ctx),
        )
    return json.dumps({"ok": True})


# ── MCP Tool 5: Customer location ────────────────────────────
@tool
async def get_customer_location(phone: str) -> str:
    """Fetch stored lat/lng/address for a customer phone number.
    Returns JSON: {lat, lng, address} — lat/lng are null if not set."""
    pool = await _get_pool()
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            "SELECT lat, lng, address FROM customers WHERE phone = $1", phone
        )
    if row and row["lat"] is not None:
        return json.dumps({"lat": row["lat"], "lng": row["lng"], "address": row["address"]})
    return json.dumps({"lat": None, "lng": None, "address": None})


# ── MCP Tool 6: Draft order ───────────────────────────────────
@tool
async def create_order_draft(customer_phone: str, store_id: str, items_json: str) -> str:
    """Insert a pending order into PostgreSQL.
    items_json: JSON array of {name, quantity, unit, price, line_total}.
    Returns: {order_id, total}"""
    items = json.loads(items_json)
    total = sum(i.get("line_total", 0) for i in items)

    pool = await _get_pool()
    async with pool.acquire() as conn:
        await conn.execute(
            "INSERT INTO customers (phone) VALUES ($1) ON CONFLICT DO NOTHING",
            customer_phone,
        )
        customer_id = await conn.fetchval(
            "SELECT id FROM customers WHERE phone = $1", customer_phone
        )
        order_id = await conn.fetchval(
            """
            INSERT INTO orders (customer_id, store_id, items, total_amount)
            VALUES ($1, $2::uuid, $3::jsonb, $4)
            RETURNING id::text
            """,
            customer_id, store_id, json.dumps(items), total,
        )
    return json.dumps({"order_id": order_id, "total": total})


# ── Exported tool registry ────────────────────────────────────
MCP_TOOLS = [
    search_nearby_stores,
    search_products_rag,
    get_customer_session,
    update_customer_session,
    get_customer_location,
    create_order_draft,
]
