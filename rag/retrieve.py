"""RAG over the CDSCO drug-alert PDFs.

rag/ingest.py fills a Chroma vector database with one chunk per alert row.
This file is the *retrieval* side, used by the search_alert_documents tool:

  1. exact_batch_hits()  - finds rows where the batch number really appears
                           (embeddings are poor at exact codes like "DOBS4590")
  2. similar_alerts()    - meaning-based search with embeddings, e.g. other
                           alerts for the same medicine, used as context

Only (1) can affect the verdict, and only when the medicine also matches
(the RAG guardrail in search_alert_documents).
"""
import re
from functools import lru_cache
import chromadb
from openai import OpenAI
from config import OLLAMA_URL, EMBED_MODEL, CHROMA_DIR

COLLECTION = "cdsco_alerts"
_embed_client = OpenAI(base_url=OLLAMA_URL, api_key="ollama")   # Ollama, not OpenAI

def embed(texts, kind):
    """Turn texts into vectors with nomic-embed-text.
    kind is "document" (when storing) or "query" (when searching): the model expects that prefix."""
    out = _embed_client.embeddings.create(
        model=EMBED_MODEL, input=[f"search_{kind}: {t}" for t in texts])
    return [d.embedding for d in out.data]

def get_collection(reset=False):
    db = chromadb.PersistentClient(path=CHROMA_DIR)
    if reset:
        try:
            db.delete_collection(COLLECTION)
        except Exception:
            pass
    return db.get_or_create_collection(COLLECTION, metadata={"hnsw:space": "cosine"})

@lru_cache(maxsize=1)
def _all_chunks():
    """Every chunk, loaded once, for the exact batch search."""
    data = get_collection().get(include=["documents", "metadatas"])
    return list(zip(data["documents"], data["metadatas"]))

def _norm(text):
    return text.upper().replace("O", "0")      # OCR and PDFs mix up O and 0

def batch_pattern(batch):
    """Batch characters in order, allowing a line break between them (PDF tables wrap),
    and not part of a longer code (so "DP214" does not match "DP2143")."""
    chars = [re.escape(ch) for ch in _norm(batch) if ch.isalnum()]
    return re.compile(r"(?<![A-Z0-9])" + r"\s{0,3}".join(chars) + r"(?![A-Z0-9])")

def exact_batch_hits(batch):
    if not batch or len(batch) < 5:            # too short: would match by chance
        return []
    pat = batch_pattern(batch)
    return [{"text": doc, **meta} for doc, meta in _all_chunks() if pat.search(_norm(doc))]

def similar_alerts(query, k=5):
    col = get_collection()
    if col.count() == 0:
        return []
    res = col.query(query_embeddings=embed([query], "query"), n_results=k,
                    include=["documents", "metadatas", "distances"])
    return [{"text": d, "similarity": round(1 - dist, 2), **m}
            for d, m, dist in zip(res["documents"][0], res["metadatas"][0], res["distances"][0])]

def is_ready():
    try:
        return get_collection().count() > 0
    except Exception:
        return False
