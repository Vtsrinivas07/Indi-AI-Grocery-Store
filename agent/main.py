"""Indi Agent — FastAPI server wrapping the LangGraph order pipeline."""
from __future__ import annotations
import os
from contextlib import asynccontextmanager

import asyncpg
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel

load_dotenv()

from graph import order_graph
from state import OrderState


# ── App lifecycle ─────────────────────────────────────────────
@asynccontextmanager
async def lifespan(app: FastAPI):
    """Create the DB pool on startup, close it on shutdown."""
    pool = await asyncpg.create_pool(
        os.environ["POSTGRES_URL"], min_size=2, max_size=10
    )
    app.state.pool = pool
    yield
    await pool.close()


app = FastAPI(title="Indi Agent", version="0.1.0", lifespan=lifespan)


# ── Request / response models ─────────────────────────────────
class OrderRequest(BaseModel):
    customer_phone: str
    raw_message: str
    session_state: str = "idle"
    session_context: dict = {}


class OrderResponse(BaseModel):
    response_text: str
    next_session_state: str = "idle"


# ── Main endpoint (called by n8n) ─────────────────────────────
@app.post("/order", response_model=OrderResponse)
async def process_order(req: OrderRequest):
    initial: OrderState = {
        "customer_phone": req.customer_phone,
        "raw_message": req.raw_message,
        "detected_language": "English",
        "session_state": req.session_state,
        "session_context": req.session_context,
        "parsed_items": [],
        "customer_lat": None,
        "customer_lng": None,
        "customer_address": None,
        "location_confirmed": False,
        "nearby_stores": [],
        "store_matches": [],
        "response_text": "",
        "next_session_state": "idle",
        "is_safe_input": True,
        "is_safe_output": True,
        "skip_to_response": False,
        "messages": [],
    }

    try:
        result = await order_graph.ainvoke(initial)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))

    return OrderResponse(
        response_text=result["response_text"],
        next_session_state=result.get("next_session_state", "idle"),
    )


# ── Meta webhook verification (GET) ──────────────────────────
@app.get("/webhook")
async def verify_webhook(request: Request):
    """Meta calls GET /webhook to verify the endpoint on first setup."""
    params = dict(request.query_params)
    if (
        params.get("hub.mode") == "subscribe"
        and params.get("hub.verify_token") == os.environ.get("WHATSAPP_VERIFY_TOKEN", "")
    ):
        return PlainTextResponse(params["hub.challenge"])
    raise HTTPException(status_code=403, detail="Verification token mismatch")


# ── Health check ──────────────────────────────────────────────
@app.get("/health")
def health():
    return {
        "status": "ok",
        "graph_nodes": list(order_graph.nodes.keys()),
    }
