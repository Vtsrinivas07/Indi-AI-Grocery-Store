"""Indi AI Kirana — FastAPI + LangGraph + 768-dim Gemini RAG Helper (port 8000)."""
from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from fastapi import Depends, FastAPI
from pydantic import BaseModel, Field

from api_key_auth import require_backend_api_key, require_langgraph_api_key
from embeddings import GeminiVectorStore, VECTOR_DIM
from graph import build_langgraph_agent
from rag import build_rag_index, search_grounded_hints


def _build_db_url() -> str | None:
    if os.environ.get("DATABASE_URL"):
        return os.environ["DATABASE_URL"]
    host = os.environ.get("POSTGRES_HOST")
    if not host:
        return None
    port = os.environ.get("POSTGRES_PORT", "5432")
    db = os.environ.get("POSTGRES_DB", "indi_kirana")
    user = os.environ.get("DB_APP_USER", "kirana_app")
    pwd = os.environ.get("DB_APP_PASSWORD", "")
    return f"postgresql://{user}:{pwd}@{host}:{port}/{db}"


vector_store = GeminiVectorStore()
langgraph_app = build_langgraph_agent(vector_store)

app = FastAPI(title="Indi AI Kirana — FastAPI + LangGraph Helper", version="1.0.0")


class RagSearchRequest(BaseModel):
    query: str = ""
    top_k: int = Field(default=5, ge=1, le=20)


class LangGraphRunRequest(BaseModel):
    customer_phone: str
    raw_message: str
    lat: float | None = None
    lng: float | None = None
    address: str | None = None
    auto_confirm: bool = False
    confirmed: bool = False


@app.get("/health")
def health() -> dict[str, Any]:
    return {
        "status": "ok",
        "service": "indi-kirana-ai-service",
        "search_store": vector_store.search_store_name,
        "embedding_model": vector_store.embedding_model,
        "vector_dim": VECTOR_DIM,
        "indexed_documents": len(vector_store._records),
    }


@app.post("/rag/index", dependencies=[Depends(require_backend_api_key)])
async def rag_index() -> dict[str, Any]:
    return await build_rag_index(vector_store, _build_db_url())


@app.post("/rag/search", dependencies=[Depends(require_backend_api_key)])
def rag_search(req: RagSearchRequest) -> dict[str, Any]:
    if not req.query.strip():
        return {"query": req.query, "matches": [], "suggested_items": [], "grounded_context": "", "search_store": vector_store.search_store_name}
    return search_grounded_hints(vector_store, req.query, top_k=req.top_k)


@app.post("/langgraph/run", dependencies=[Depends(require_langgraph_api_key)])
async def langgraph_run(req: LangGraphRunRequest) -> dict[str, Any]:
    result = await langgraph_app.ainvoke({
        "customer_phone": req.customer_phone,
        "raw_message": req.raw_message,
        "lat": req.lat,
        "lng": req.lng,
        "address": req.address,
        "auto_confirm": False if not req.auto_confirm else True,
        "confirmed": req.confirmed,
        "intent": "order",
        "language": "English",
        "parsed_items": [],
        "rag_hints": {},
        "location_valid": False,
        "backend_result": {},
        "response_text": "",
    })
    return {
        "intent": result["intent"],
        "language": result["language"],
        "parsed_items": result["parsed_items"],
        "location_valid": result["location_valid"],
        "auto_confirm": req.auto_confirm,
        "response_text": result["response_text"],
        "backend_result": result["backend_result"],
    }
