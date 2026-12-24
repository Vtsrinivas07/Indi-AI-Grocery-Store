"""Unit tests for LangGraph nodes (no network calls needed)."""
import json
import pytest
from unittest.mock import patch, MagicMock
from state import OrderState


def make_state(**overrides) -> OrderState:
    defaults: OrderState = {
        "customer_phone": "919876543210",
        "raw_message": "2kg tomatoes and 1kg onions",
        "detected_language": "English",
        "session_state": "idle",
        "session_context": {},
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
    defaults.update(overrides)
    return defaults


# ── Guardrails tests ──────────────────────────────────────────
def test_guardrails_input_grocery_passes():
    from nodes import guardrails_input_node
    result = guardrails_input_node(make_state(raw_message="2kg tomatoes please"))
    assert result["is_safe_input"] is True
    assert result["skip_to_response"] is False


def test_guardrails_input_short_reply_passes():
    from nodes import guardrails_input_node
    result = guardrails_input_node(make_state(raw_message="1"))
    assert result["is_safe_input"] is True


def test_guardrails_input_offtopic_blocked():
    from nodes import guardrails_input_node
    result = guardrails_input_node(
        make_state(raw_message="Tell me about the cricket match weather forecast")
    )
    assert result["skip_to_response"] is True


# ── Parse order ───────────────────────────────────────────────
@patch("nodes._get_llm")
def test_parse_order_english(mock_get_llm):
    from nodes import parse_order_node
    mock_resp = MagicMock()
    mock_resp.content = json.dumps({
        "lang": "English",
        "items": [
            {"name": "tomatoes", "quantity": 2, "unit": "kg"},
            {"name": "onions", "quantity": 1, "unit": "kg"},
        ]
    })
    mock_get_llm.return_value.invoke.return_value = mock_resp

    result = parse_order_node(make_state())
    assert len(result["parsed_items"]) == 2
    assert result["parsed_items"][0]["name"] == "tomatoes"
    assert result["detected_language"] == "English"


@patch("nodes._get_llm")
def test_parse_order_fallback_on_bad_json(mock_get_llm):
    from nodes import parse_order_node
    mock_resp = MagicMock()
    mock_resp.content = "not valid json at all"
    mock_get_llm.return_value.invoke.return_value = mock_resp

    state = make_state(raw_message="sabzi chahiye")
    result = parse_order_node(state)
    assert len(result["parsed_items"]) == 1
    assert result["parsed_items"][0]["name"] == "sabzi chahiye"


# ── Build response ────────────────────────────────────────────
def test_build_response_with_good_match():
    from nodes import build_response_node
    state = make_state(
        store_matches=[{
            "store_id": "uuid-1",
            "store_name": "Fresh Mart",
            "distance_km": 1.2,
            "min_order": 100,
            "products": [{
                "requested": "tomatoes",
                "quantity": 2.0,
                "unit": "kg",
                "matched_name": "Tomatoes",
                "price": 32.0,
                "product_unit": "kg",
                "available": True,
                "line_total": 64.0,
            }],
            "basket_total": 64.0,
            "meets_minimum": True,
        }]
    )
    result = build_response_node(state)
    assert "Fresh Mart" in result["response_text"]
    assert "32.0" in result["response_text"]
    assert result["next_session_state"] == "awaiting_store_selection"


def test_build_response_empty_matches():
    from nodes import build_response_node
    result = build_response_node(make_state(store_matches=[]))
    assert "No matching" in result["response_text"]


# ── Guardrails output ─────────────────────────────────────────
def test_guardrails_output_truncates_long_response():
    from nodes import guardrails_output_node
    long_text = "x" * 5000
    result = guardrails_output_node(make_state(response_text=long_text))
    assert len(result["response_text"]) < 4100
    assert result["is_safe_output"] is True


def test_guardrails_output_handles_empty():
    from nodes import guardrails_output_node
    result = guardrails_output_node(make_state(response_text=""))
    assert result["response_text"] != ""
