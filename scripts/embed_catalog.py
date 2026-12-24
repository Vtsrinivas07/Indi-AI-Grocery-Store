#!/usr/bin/env python3
"""
Batch-embed all products from PostgreSQL into Pinecone.
Run once after seeding, and again whenever the catalogue changes.

Usage:
    cd indi
    python scripts/embed_catalog.py
"""
import asyncio
import os
import sys

# Allow importing from agent/
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "agent"))

import asyncpg
from dotenv import load_dotenv

load_dotenv()

from embeddings import get_embedding_service


async def embed_all():
    pool = await asyncpg.create_pool(os.environ["POSTGRES_URL"])
    svc = get_embedding_service()

    async with pool.acquire() as conn:
        products = await conn.fetch("""
            SELECT p.id::text, p.store_id::text, p.name,
                   p.aliases, p.price, p.unit, p.stock_available
            FROM products p
        """)

    total = len(products)
    print(f"Embedding {total} products into Pinecone...")

    for i, p in enumerate(products, 1):
        svc.upsert_product(
            store_id=p["store_id"],
            product_id=p["id"],
            name=p["name"],
            aliases=list(p["aliases"] or []),
            price=float(p["price"]),
            unit=p["unit"],
            available=bool(p["stock_available"]),
        )
        if i % 10 == 0 or i == total:
            print(f"  {i}/{total}")

    print("\n✅ Catalogue embedded successfully.")
    await pool.close()


if __name__ == "__main__":
    asyncio.run(embed_all())
