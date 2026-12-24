"""Tests for ai-service (FastAPI + LangGraph + 768-dim local cosine RAG)."""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path
from fastapi.testclient import TestClient

AI_DIR = Path(__file__).resolve().parents[1]
if str(AI_DIR) not in sys.path:
    sys.path.insert(0, str(AI_DIR))

_TMP_DIR = tempfile.TemporaryDirectory()
os.environ["RAG_INDEX_PATH"] = str(Path(_TMP_DIR.name) / "test_rag_index.json")
os.environ["PINECONE_API_KEY"] = ""
os.environ["GEMINI_API_KEY"] = ""
os.environ["BACKEND_API_KEY"] = "test-backend-secret"
os.environ["LANGGRAPH_WEBHOOK_KEY"] = "test-lg-secret"

import main as ai_main  # noqa: E402

client = TestClient(ai_main.app)


def test_health_reports_gemini_embedding_001_and_local_cosine():
    resp = client.get("/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert body["search_store"] == "local-cosine"
    assert body["embedding_model"] == "gemini-embedding-001"
    assert body["vector_dim"] == 768


def test_rag_requires_api_key_and_indexes_and_searches_combos():
    unauth = client.post("/rag/search", json={"query": "dal chawal combo"})
    assert unauth.status_code == 401

    idx = client.post("/rag/index", headers={"x-api-key": "test-backend-secret"})
    assert idx.status_code == 200
    assert idx.json()["vector_dim"] == 768
    assert idx.json()["combos_indexed"] >= 4

    search = client.post(
        "/rag/search",
        headers={"x-api-key": "test-backend-secret"},
        json={"query": "dal chawal combo", "top_k": 3},
    )
    assert search.status_code == 200
    data = search.json()
    assert data["search_store"] == "local-cosine"
    titles = [m["title"] for m in data["matches"]]
    assert "Dal Chawal Combo" in titles
    suggested = [i["name"] for i in data["suggested_items"]]
    assert "Basmati Rice" in suggested or "Toor Dal" in suggested


def test_langgraph_enforces_webhook_key_and_rejects_city_only_address():
    unauth = client.post(
        "/langgraph/run",
        json={"customer_phone": "919876543210", "raw_message": "1 salt, 1 milk", "address": "Hyderabad"},
    )
    assert unauth.status_code == 401

    resp = client.post(
        "/langgraph/run",
        headers={"x-api-key": "test-lg-secret"},
        json={"customer_phone": "919876543210", "raw_message": "1 salt, 1 milk", "address": "Hyderabad"},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["location_valid"] is False
    assert body["auto_confirm"] is False
    assert "location pin" in body["response_text"].lower()


def test_langgraph_answers_question_without_ordering():
    resp = client.post(
        "/langgraph/run",
        headers={"x-api-key": "test-lg-secret"},
        json={"customer_phone": "919876543210", "raw_message": "Do you have Heritage Milk?"},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["intent"] == "question"
    assert body["backend_result"]["mode"] == "read_only_answer"
