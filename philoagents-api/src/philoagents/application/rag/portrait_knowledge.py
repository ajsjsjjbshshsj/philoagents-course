"""Small, sourced, speaker-scoped collection for the playable cast.

A standalone MongoDB instance has no Atlas Search. Keep the normalized vectors in
MongoDB and score only the current speaker's small set in the API process.
"""
import json
from functools import lru_cache
from pathlib import Path

from loguru import logger

from philoagents.config import settings
from philoagents.infrastructure.mongo.database import get_database

COLLECTION = "portrait_knowledge"
MODEL = "BAAI/bge-small-zh-v1.5"
DATA = Path(__file__).resolve().parents[2] / "domain" / "portrait_knowledge.json"
NOTES = json.loads(DATA.read_text(encoding="utf-8"))
_vectors = {}
_legacy_speakers = set()


@lru_cache(maxsize=1)
def encoder():
    from sentence_transformers import SentenceTransformer

    return SentenceTransformer(MODEL, device=settings.RAG_DEVICE, local_files_only=True)


def documents():
    for speaker, notes in NOTES.items():
        for note in notes:
            key = note.get("note_id") or note["keywords"].split()[0]
            yield {
                "_id": f"cast:{speaker}:{key}",
                "philosopher_id": speaker,
                **note,
            }


def seed(collection):
    collection.create_index("philosopher_id")
    existing = {
        doc["_id"]: doc
        for doc in collection.find(
            {"model": MODEL, "embedding.0": {"$exists": True}}, {"embedding": 0}
        )
    }
    rows = [
        row for row in documents()
        if not existing.get(row["_id"], {}).items() >= row.items()
    ]
    if not rows:
        return 0
    vectors = encoder().encode(
        [r["keywords"] + " " + r["text"] for r in rows], normalize_embeddings=True
    )
    for row, vector in zip(rows, vectors, strict=True):
        key = row.pop("_id")
        collection.update_one(
            {"_id": key},
            {"$set": {**row, "model": MODEL, "embedding": vector.tolist()}},
            upsert=True,
        )
    return len(rows)


def load_index():
    """Read once per process. Ignore stale vectors after a source edit."""
    global _vectors
    db = get_database()
    _legacy_speakers.clear()
    _legacy_speakers.update(db[settings.MONGO_LONG_TERM_MEMORY_COLLECTION].distinct("philosopher_id"))
    collection = db[COLLECTION]
    records = {row["_id"]: row for row in collection.find({"model": MODEL})}
    vectors = {}
    for doc in documents():
        row = records.get(doc["_id"], {})
        if all(row.get(k) == v for k, v in doc.items()) and row.get("embedding"):
            vectors[(doc["philosopher_id"], doc["keywords"])] = row["embedding"]
    if vectors:
        try:
            encoder()
        except (OSError, ValueError, RuntimeError):
            logger.warning("Local BGE model unavailable. Using keyword retrieval.")
            vectors = {}
    _vectors = vectors
    logger.info("Portrait knowledge loaded | vectors: {}", len(vectors))


def has_legacy_notes(speaker: str) -> bool:
    return speaker in _legacy_speakers


def search(speaker: str, query: str) -> list[dict]:
    notes = NOTES.get(speaker, [])
    text = query.strip().casefold()
    if not text or not notes:
        return []
    vector = None
    if any((speaker, row["keywords"]) in _vectors for row in notes):
        vector = encoder().encode(text, normalize_embeddings=True)
    ranked = []
    for row in notes:
        hits = sum(term.casefold() in text for term in row["keywords"].split())
        candidate = _vectors.get((speaker, row["keywords"]))
        score = 0.0
        if vector is not None and candidate is not None and len(vector) == len(candidate):
            score = float(vector @ candidate)
        # Short greetings and vague continuations shouldn't trigger a lecture.
        if hits or (len(text) >= 5 and score >= .47):
            ranked.append((hits + score, row))
    ranked.sort(key=lambda pair: pair[0], reverse=True)
    return [row for _, row in ranked[:2]]


def context(speaker: str, query: str) -> str:
    return "\n".join(row["text"] for row in search(speaker, query))
