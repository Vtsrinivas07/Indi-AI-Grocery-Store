"""
HuggingFace sentence-transformer + Pinecone embedding service.
Used for RAG product matching across store catalogues.
"""
from __future__ import annotations
import os
from functools import lru_cache

from sentence_transformers import SentenceTransformer

DIMENSION = 384         # paraphrase-multilingual-MiniLM-L12-v2
MATCH_THRESHOLD = 0.65  # minimum cosine similarity to consider a product matched


class EmbeddingService:
    def __init__(self):
        from pinecone import Pinecone, ServerlessSpec

        model_name = os.environ.get(
            "HF_MODEL",
            "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2",
        )
        # Loads from local cache if already downloaded (Dockerfile pre-pulls it)
        self.model = SentenceTransformer(model_name)

        pc = Pinecone(api_key=os.environ["PINECONE_API_KEY"])
        index_name = os.environ.get("PINECONE_INDEX", "indi-products")

        existing_names = [idx.name for idx in pc.list_indexes()]
        if index_name not in existing_names:
            pc.create_index(
                name=index_name,
                dimension=DIMENSION,
                metric="cosine",
                spec=ServerlessSpec(cloud="aws", region="us-east-1"),
            )

        self.index = pc.Index(index_name)

    # ── Core: embed text ──────────────────────────────────────
    def embed(self, text: str) -> list[float]:
        return self.model.encode(text, normalize_embeddings=True).tolist()

    # ── Upsert a product into its store's namespace ───────────
    def upsert_product(
        self,
        store_id: str,
        product_id: str,
        name: str,
        aliases: list[str],
        price: float,
        unit: str,
        available: bool = True,
    ) -> None:
        rich_text = f"{name} {' '.join(aliases or [])}"
        vector = self.embed(rich_text)

        self.index.upsert(
            vectors=[{
                "id": f"{store_id}:{product_id}",
                "values": vector,
                "metadata": {
                    "store_id": store_id,
                    "product_id": product_id,
                    "name": name,
                    "price": price,
                    "unit": unit,
                    "stock_available": available,
                },
            }],
            namespace=store_id,   # one namespace per store for clean isolation
        )

    # ── Search a store's namespace ────────────────────────────
    def search(self, store_id: str, query: str, top_k: int = 1) -> list[dict]:
        vec = self.embed(query)
        results = self.index.query(
            vector=vec,
            top_k=top_k,
            namespace=store_id,
            include_metadata=True,
        )
        return [m for m in results.get("matches", []) if m["score"] >= MATCH_THRESHOLD]

    # ── Delete a product ──────────────────────────────────────
    def delete_product(self, store_id: str, product_id: str) -> None:
        self.index.delete(ids=[f"{store_id}:{product_id}"], namespace=store_id)


@lru_cache(maxsize=1)
def get_embedding_service() -> EmbeddingService:
    """Singleton — initialised once per process."""
    return EmbeddingService()
