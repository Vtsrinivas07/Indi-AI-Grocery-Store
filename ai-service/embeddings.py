"""
768-dimension embedding and vector search service for Indi AI Kirana.

- Uses Google Gemini `gemini-embedding-001` (output_dimensionality=768),
  replacing retired `text-embedding-004` (Guide Section 7 / Section 15).
- Uses zero-cost local NumPy cosine similarity persisted to disk when
  `PINECONE_API_KEY` is empty; uses Pinecone automatically when configured.
- Falls back to deterministic 768-dim trigram embeddings when `GEMINI_API_KEY`
  is unset (useful for zero-cost offline tests).
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
from typing import Any

import numpy as np

VECTOR_DIM = 768
DEFAULT_EMBEDDING_MODEL = "gemini-embedding-001"
DEFAULT_INDEX_PATH = Path(__file__).resolve().parent / "data" / "rag_index.json"


def _normalize(vec: list[float] | np.ndarray) -> np.ndarray:
    arr = np.asarray(vec, dtype=np.float32)
    if arr.shape != (VECTOR_DIM,):
        if arr.size > VECTOR_DIM:
            arr = arr[:VECTOR_DIM]
        else:
            arr = np.pad(arr, (0, VECTOR_DIM - arr.size))
    norm = float(np.linalg.norm(arr))
    if norm > 0:
        arr = arr / norm
    return arr


def _local_deterministic_embed(text: str) -> list[float]:
    """Offline 768-dim character n-gram hashing embedding for test/zero-key mode."""
    vec = np.zeros(VECTOR_DIM, dtype=np.float32)
    clean = " ".join(text.lower().split())
    if not clean:
        return vec.tolist()
    padded = f" {clean} "
    tokens = clean.split()
    ngrams = [padded[i : i + 3] for i in range(max(1, len(padded) - 2))] + tokens
    for tok in ngrams:
        digest = hashlib.blake2b(tok.encode("utf-8"), digest_size=8).digest()
        idx = int.from_bytes(digest[:4], "little") % VECTOR_DIM
        sign = 1.0 if (digest[4] & 1) == 0 else -1.0
        weight = 2.0 if tok in tokens else 1.0
        vec[idx] += sign * weight
    return _normalize(vec).tolist()


class GeminiVectorStore:
    def __init__(self, index_path: Path | None = None):
        self.index_path = index_path or Path(os.environ.get("RAG_INDEX_PATH", str(DEFAULT_INDEX_PATH)))
        self.embedding_model = os.environ.get("GEMINI_EMBEDDING_MODEL", DEFAULT_EMBEDDING_MODEL)
        self.pinecone_api_key = os.environ.get("PINECONE_API_KEY", "").strip()
        self.pinecone_index_name = os.environ.get("PINECONE_INDEX", "indi-products")
        self._records: list[dict[str, Any]] = []
        self._pc_index = None
        self._load_local()

    @property
    def search_store_name(self) -> str:
        return "pinecone" if self.pinecone_api_key else "local-cosine"

    def _load_local(self) -> None:
        if self.index_path.exists():
            try:
                data = json.loads(self.index_path.read_text(encoding="utf-8"))
                if isinstance(data, list):
                    self._records = data
            except Exception:
                self._records = []

    def _save_local(self) -> None:
        self.index_path.parent.mkdir(parents=True, exist_ok=True)
        self.index_path.write_text(json.dumps(self._records, ensure_ascii=False), encoding="utf-8")

    def _get_pinecone_index(self):
        if self._pc_index is not None:
            return self._pc_index
        from pinecone import Pinecone, ServerlessSpec

        pc = Pinecone(api_key=self.pinecone_api_key)
        existing = [idx.name for idx in pc.list_indexes()]
        if self.pinecone_index_name not in existing:
            pc.create_index(
                name=self.pinecone_index_name,
                dimension=VECTOR_DIM,
                metric="cosine",
                spec=ServerlessSpec(cloud="aws", region="us-east-1"),
            )
        self._pc_index = pc.Index(self.pinecone_index_name)
        return self._pc_index

    def embed_text(self, text: str, task_type: str = "RETRIEVAL_DOCUMENT") -> list[float]:
        api_key = os.environ.get("GEMINI_API_KEY", "").strip()
        if not api_key or api_key.startswith("your_"):
            return _local_deterministic_embed(text)

        try:
            from google import genai
            from google.genai import types

            client = genai.Client(api_key=api_key)
            resp = client.models.embed_content(
                model=self.embedding_model,
                contents=text,
                config=types.EmbedContentConfig(
                    output_dimensionality=VECTOR_DIM,
                    task_type=task_type,
                ),
            )
            values = resp.embeddings[0].values
            return _normalize(list(values)).tolist()
        except Exception:
            return _local_deterministic_embed(text)

    def upsert_documents(self, docs: list[dict[str, Any]]) -> int:
        if not docs:
            return 0

        enriched: list[dict[str, Any]] = []
        for doc in docs:
            vec = self.embed_text(doc["text"], task_type="RETRIEVAL_DOCUMENT")
            enriched.append({
                "id": doc["id"],
                "kind": doc["kind"],
                "title": doc["title"],
                "text": doc["text"],
                "metadata": doc.get("metadata", {}),
                "vector": vec,
            })

        if self.pinecone_api_key:
            index = self._get_pinecone_index()
            vectors = [
                {
                    "id": d["id"],
                    "values": d["vector"],
                    "metadata": {
                        "kind": d["kind"],
                        "title": d["title"],
                        "text": d["text"][:500],
                        "suggested_items_json": json.dumps(d["metadata"].get("suggested_items", [])),
                    },
                }
                for d in enriched
            ]
            index.upsert(vectors=vectors, namespace="indi-kirana")
        else:
            by_id = {r["id"]: r for r in self._records}
            for item in enriched:
                by_id[item["id"]] = item
            self._records = list(by_id.values())
            self._save_local()

        return len(enriched)

    def search(self, query: str, top_k: int = 5) -> list[dict[str, Any]]:
        if not query.strip():
            return []
        q_vec = np.asarray(self.embed_text(query, task_type="RETRIEVAL_QUERY"), dtype=np.float32)

        if self.pinecone_api_key:
            index = self._get_pinecone_index()
            res = index.query(vector=q_vec.tolist(), top_k=top_k, namespace="indi-kirana", include_metadata=True)
            out: list[dict[str, Any]] = []
            for m in res.get("matches", []):
                meta = m.get("metadata", {})
                items_raw = meta.get("suggested_items_json", "[]")
                out.append({
                    "id": m["id"],
                    "score": round(float(m["score"]), 4),
                    "kind": meta.get("kind", "product"),
                    "title": meta.get("title", ""),
                    "text": meta.get("text", ""),
                    "metadata": {"suggested_items": json.loads(items_raw)},
                })
            return out

        if not self._records:
            return []

        scored: list[dict[str, Any]] = []
        for rec in self._records:
            r_vec = np.asarray(rec["vector"], dtype=np.float32)
            score = float(np.dot(q_vec, r_vec))
            scored.append({
                "id": rec["id"],
                "score": round(score, 4),
                "kind": rec["kind"],
                "title": rec["title"],
                "text": rec["text"],
                "metadata": rec.get("metadata", {}),
            })
        scored.sort(key=lambda x: x["score"], reverse=True)
        return scored[:top_k]
