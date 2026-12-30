from datetime import datetime, timezone
from functools import lru_cache

from pymongo import ASCENDING

from philoagents.config import settings
from philoagents.domain.cast import GUESTS, PORTRAITS
from philoagents.domain.emotion import EMOTIONS, clean_reply, split_emotion
from philoagents.infrastructure.mongo.database import get_database


OPENING = "假如你最好的朋友，过着你最近这几天的日子。你会劝他再撑一撑，还是先歇一歇？"


@lru_cache(maxsize=1)
def _collection():
    return get_database()[settings.MONGO_CHAT_HISTORY_COLLECTION]


def ensure_indexes() -> None:
    """The history panel always reads one player's one NPC, newest first."""
    _collection().create_index("expires_at", expireAfterSeconds=0, name="failed_turn_expiry")
    _collection().create_index(
        [
            ("player_id", ASCENDING),
            ("philosopher_id", ASCENDING),
            ("created_at", ASCENDING),
        ],
        name="player_philosopher_time",
    )


def open_socrates(player_id: str) -> dict:
    return open_portrait(player_id, "socrates")


def open_portrait(player_id: str, philosopher_id: str) -> dict:
    """Resume existing conversations. A deterministic id makes concurrent first visits safe."""
    latest = get_turns(player_id, philosopher_id, limit=1)
    if latest:
        return latest[0]
    opening = {
        "player_id": player_id,
        "philosopher_id": philosopher_id,
        "kind": "opening",
        "assistant_message": OPENING if philosopher_id == "socrates" else GUESTS[philosopher_id].opening,
        "emotion": "questioning",
        "turn_index": 0,
        "created_at": datetime.now(timezone.utc),
    }
    _collection().update_one(
        {"_id": f"{philosopher_id}:opening:{player_id}"}, {"$setOnInsert": opening}, upsert=True
    )
    return get_turns(player_id, philosopher_id, limit=1)[0]


def save_turn(
        player_id: str,
        philosopher_id: str,
        user_message: str,
        assistant_message: str,
        *,
        emotion: str | None = None,
        turn_index: int | None = None,
        sources: list[dict] | None = None,
        timing: dict | None = None,
        debate: dict | None = None,
        receipt=None,
) -> bool:
    """保存一轮完整的玩家与 NPC 对话。"""

    document = {
        "player_id": player_id,
        "philosopher_id": philosopher_id,
        "user_message": user_message,
        "assistant_message": assistant_message,
        "created_at": datetime.now(timezone.utc),
    }

    if philosopher_id in PORTRAITS:
        document.update(kind="dialogue", emotion=emotion if emotion in EMOTIONS else "calm")
        if sources:
            document["sources"] = sources
        if turn_index is not None:
            document["turn_index"] = turn_index
    if receipt:
        if debate:
            document["debate"] = debate
        if timing:
            document["timing"] = timing
        return receipt.finish({**document, "state": "saved"})
    _collection().insert_one(document)
    return True


def get_turns(
        player_id: str,
        philosopher_id: str,
        limit: int = 100,
) -> list[dict]:
    """查询某位玩家与某位 NPC 最近的聊天记录。"""

    documents = list(
        _collection()
        .find(
            {
                "player_id": player_id,
                "philosopher_id": philosopher_id,
            },
            {
                "_id": 0,
                "user_message": 1,
                "assistant_message": 1,
                "emotion": 1,
                "kind": 1,
                "turn_index": 1,
                "debate.round": 1,
                "debate.evidence": 1,
                "debate.verdict": 1,
                "sources": 1,
                "created_at": 1,
            },
        )
        .sort([("created_at", -1), ("_id", -1)])
        .limit(limit)
    )

    documents.reverse()

    for document in documents:
        if philosopher_id in PORTRAITS:
            document["assistant_message"], legacy = split_emotion(clean_reply(document["assistant_message"]))
            if document.get("emotion") not in EMOTIONS:
                document["emotion"] = legacy
        document["created_at"] = (
            document["created_at"].isoformat()
        )

    return documents
