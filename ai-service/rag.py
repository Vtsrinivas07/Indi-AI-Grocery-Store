"""RAG indexing and grounded search for products, store policies, and recipe combos."""
from __future__ import annotations

import os
from typing import Any
import asyncpg

from embeddings import GeminiVectorStore

STORE_POLICIES: list[dict[str, Any]] = [
    {
        "id": "policy:radius",
        "kind": "policy",
        "title": "Delivery Radius Policy",
        "text": "Indi AI Kirana delivers strictly from partner kirana shops within 1 km of your pinned or street address.",
        "metadata": {"suggested_items": []},
    },
    {
        "id": "policy:minimum",
        "kind": "policy",
        "title": "Minimum Order & Free Delivery",
        "text": "Minimum order amount is INR 100 per shop. Delivery fee is INR 0 (free) on every eligible order of INR 100 or more.",
        "metadata": {"suggested_items": []},
    },
    {
        "id": "policy:payment",
        "kind": "policy",
        "title": "Cash on Delivery (COD)",
        "text": "All orders are Cash on Delivery (COD) only. No online payment is taken; nothing is ordered until you reply YES.",
        "metadata": {"suggested_items": []},
    },
    {
        "id": "policy:limits",
        "kind": "policy",
        "title": "Draft Expiry & Spam Rate Limit",
        "text": "Order summaries wait 30 minutes for YES or NO confirmation. Customers can send up to 15 messages per 10 minutes.",
        "metadata": {"suggested_items": []},
    },
]

RECIPE_COMBOS: list[dict[str, Any]] = [
    {
        "id": "combo:dal-chawal",
        "kind": "combo",
        "title": "Dal Chawal Combo",
        "text": "dal chawal combo indian rice and lentils meal: Basmati Rice, Toor Dal, Tata Salt, Onions, Tomatoes",
        "metadata": {
            "suggested_items": [
                {"name": "Basmati Rice", "qty": 1},
                {"name": "Toor Dal", "qty": 1},
                {"name": "Tata Salt", "qty": 1},
            ]
        },
    },
    {
        "id": "combo:chai-nashta",
        "kind": "combo",
        "title": "Chai Nashta Combo",
        "text": "chai nashta tea biscuits bread morning breakfast combo: Red Label Tea, Heritage Milk, Refined Sugar, Parle-G Biscuits, White Bread",
        "metadata": {
            "suggested_items": [
                {"name": "Red Label Tea", "qty": 1},
                {"name": "Heritage Milk", "qty": 1},
                {"name": "Refined Sugar", "qty": 1},
                {"name": "Parle-G Biscuits", "qty": 1},
            ]
        },
    },
    {
        "id": "combo:breakfast-eggs",
        "kind": "combo",
        "title": "Breakfast Bread Omelette Combo",
        "text": "breakfast bread omelette toast eggs butter morning meal combo: Farm Eggs, White Bread, Amul Butter, Onions, Tomatoes",
        "metadata": {
            "suggested_items": [
                {"name": "Farm Eggs", "qty": 1},
                {"name": "White Bread", "qty": 1},
                {"name": "Amul Butter", "qty": 1},
            ]
        },
    },
    {
        "id": "combo:poha-tiffin",
        "kind": "combo",
        "title": "Kanda Poha Tiffin Combo",
        "text": "poha breakfast tiffin atukulu aval combo: Tata Sampann Poha, Onions, Green Chillies, Fresh Coriander",
        "metadata": {
            "suggested_items": [
                {"name": "Tata Sampann Poha", "qty": 1},
                {"name": "Onions", "qty": 1},
                {"name": "Green Chillies", "qty": 1},
            ]
        },
    },
]

FALLBACK_CATALOG: list[dict[str, Any]] = [
    {"id": "P024", "name": "Tata Salt", "aliases": ["salt", "namak", "uppu"], "category": "staples", "unit": "kg"},
    {"id": "P022", "name": "Heritage Milk", "aliases": ["milk", "doodh", "palu"], "category": "dairy", "unit": "litre"},
    {"id": "P023", "name": "White Bread", "aliases": ["bread", "pav", "double roti"], "category": "bakery", "unit": "loaf"},
    {"id": "P004", "name": "Basmati Rice (1 kg)", "aliases": ["rice", "chawal", "biyyam"], "category": "grains", "unit": "kg"},
    {"id": "P005", "name": "Toor Dal (1 kg)", "aliases": ["dal", "pappu", "lentils"], "category": "pulses", "unit": "kg"},
]


async def load_product_docs_from_db(database_url: str | None) -> list[dict[str, Any]]:
    if not database_url:
        return [
            {
                "id": f"product:{p['id']}",
                "kind": "product",
                "title": p["name"],
                "text": f"{p['name']} {' '.join(p['aliases'])} {p['category']} {p['unit']}",
                "metadata": {"suggested_items": [{"name": p["name"], "qty": 1}]},
            }
            for p in FALLBACK_CATALOG
        ]

    conn = await asyncpg.connect(database_url)
    try:
        rows = await conn.fetch(
            "SELECT id, name, aliases, category, unit, COALESCE(description, '') AS description FROM products WHERE is_active = true"
        )
        return [
            {
                "id": f"product:{r['id']}",
                "kind": "product",
                "title": r["name"],
                "text": f"{r['name']} {' '.join(r['aliases'] or [])} {r['category']} {r['unit']} {r['description']}",
                "metadata": {"suggested_items": [{"name": r["name"], "qty": 1}]},
            }
            for r in rows
        ]
    finally:
        await conn.close()


async def build_rag_index(store: GeminiVectorStore, database_url: str | None = None) -> dict[str, Any]:
    product_docs = await load_product_docs_from_db(database_url)
    all_docs = product_docs + STORE_POLICIES + RECIPE_COMBOS
    count = store.upsert_documents(all_docs)
    return {
        "indexed_count": count,
        "products_indexed": len(product_docs),
        "policies_indexed": len(STORE_POLICIES),
        "combos_indexed": len(RECIPE_COMBOS),
        "search_store": store.search_store_name,
        "embedding_model": store.embedding_model,
        "vector_dim": 768,
    }


def search_grounded_hints(store: GeminiVectorStore, query: str, top_k: int = 5) -> dict[str, Any]:
    if not store._records and not store.pinecone_api_key:
        # Ensure baseline combos/policies are searchable even before manual /rag/index
        store.upsert_documents(
            [
                {
                    "id": f"product:{p['id']}",
                    "kind": "product",
                    "title": p["name"],
                    "text": f"{p['name']} {' '.join(p['aliases'])} {p['category']} {p['unit']}",
                    "metadata": {"suggested_items": [{"name": p["name"], "qty": 1}]},
                }
                for p in FALLBACK_CATALOG
            ]
            + STORE_POLICIES
            + RECIPE_COMBOS
        )

    matches = store.search(query, top_k=top_k)
    suggested_items: list[dict[str, Any]] = []
    seen: set[str] = set()
    grounded_lines: list[str] = []

    for m in matches:
        grounded_lines.append(f"[{m['kind']}] {m['title']}: {m['text']}")
        for item in m.get("metadata", {}).get("suggested_items", []):
            key = item["name"].lower()
            if key not in seen:
                seen.add(key)
                suggested_items.append(item)

    return {
        "query": query,
        "matches": matches,
        "suggested_items": suggested_items[:8],
        "grounded_context": "\n".join(grounded_lines),
        "search_store": store.search_store_name,
    }
