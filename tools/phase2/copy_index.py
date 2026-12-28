"""Seed the local real-model preview with only published English BGE-M3 passages."""

from pymongo import MongoClient


def copy(source, dest):
    count = 0
    for manifest in source.portrait_english_active.find({"model": "BAAI/bge-m3"}):
        speaker = manifest["_id"]
        ids = manifest["ids"]
        if not ids or len(ids) != len(set(ids)):
            raise ValueError(f"Invalid manifest for {speaker}")
        selector = {
            "_id": {"$in": ids},
            "philosopher_id": speaker,
            "language": "en",
            "model": "BAAI/bge-m3",
            "embedding": {"$size": 1024},
        }
        if source.portrait_english.count_documents(selector) != len(ids):
            raise ValueError(f"Incomplete snapshot for {speaker}")
        # Reuse immutable rows on subsequent runs. Publish only complete snapshots.
        existing = {r["_id"] for r in dest.portrait_english.find(selector, {"_id": 1})}
        if len(existing) != len(ids):
            missing = [key for key in ids if key not in existing]
            dest.portrait_english.insert_many(
                list(
                    source.portrait_english.find({**selector, "_id": {"$in": missing}})
                )
            )
        if dest.portrait_english.count_documents(selector) != len(ids):
            raise ValueError(f"Incomplete local copy for {speaker}")
        if dest.portrait_english_active.find_one({"_id": speaker}) != manifest:
            dest.portrait_english_active.replace_one(
                {"_id": speaker}, manifest, upsert=True
            )
        count += len(ids)
    if not count:
        raise RuntimeError("Missing the local English index")
    print(f"Verified {count} published passages")


if __name__ == "__main__":
    options = dict(directConnection=True, serverSelectionTimeoutMS=5000)
    with (
        MongoClient("127.0.0.1", 37242, **options) as old,
        MongoClient("127.0.0.1", 27962, **options) as new,
    ):
        copy(old.socrates3d_preview, new.phase2_live)
