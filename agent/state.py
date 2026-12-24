"""LangGraph state definition for the Indi order flow."""
from __future__ import annotations
from typing import TypedDict, List, Optional, Annotated
import operator


class ParsedItem(TypedDict):
    name: str
    quantity: float
    unit: str


class ProductMatch(TypedDict):
    requested: str
    quantity: float
    unit: str
    matched_name: Optional[str]
    price: Optional[float]
    product_unit: Optional[str]
    available: bool
    line_total: float


class StoreMatch(TypedDict):
    store_id: str
    store_name: str
    distance_km: float
    min_order: int
    products: List[ProductMatch]
    basket_total: float
    meets_minimum: bool


class OrderState(TypedDict):
    # ── Incoming ──────────────────────────────────────────────
    customer_phone: str
    raw_message: str
    detected_language: str

    # ── Conversation session ───────────────────────────────────
    session_state: str    # idle | awaiting_address | awaiting_store_selection | awaiting_confirmation
    session_context: dict

    # ── Parsed order ──────────────────────────────────────────
    parsed_items: List[ParsedItem]

    # ── Customer location ─────────────────────────────────────
    customer_lat: Optional[float]
    customer_lng: Optional[float]
    customer_address: Optional[str]
    location_confirmed: bool

    # ── Store discovery ───────────────────────────────────────
    nearby_stores: List[dict]

    # ── RAG product matching (Pinecone) ───────────────────────
    store_matches: List[StoreMatch]

    # ── Output ────────────────────────────────────────────────
    response_text: str
    next_session_state: str

    # ── Safety / routing ──────────────────────────────────────
    is_safe_input: bool
    is_safe_output: bool
    skip_to_response: bool   # True → jump straight to guardrails_output

    # ── Agent message log ─────────────────────────────────────
    messages: Annotated[List, operator.add]
