"""Upsert only the curated portrait notes. Restart the API to reload its snapshot."""
from philoagents.application.rag.portrait_knowledge import COLLECTION, seed
from philoagents.infrastructure.mongo.database import get_database


if __name__ == "__main__":
    db = get_database()
    count = seed(db[COLLECTION])
    print(f"Upserted {count} notes into {db.name}.{COLLECTION}")
