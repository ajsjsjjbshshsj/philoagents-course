"""Only completed receipts have player_id and philosopher_id. Older history
readers also skip pending requests and failures during a rolling release.
"""

import hashlib
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError

from philoagents.domain.debate import Debate
from philoagents.domain.emotion import clean_reply
from philoagents.domain.temporary_reply import temporary_reply
from philoagents.infrastructure import chat_history


class RequestConflict(Exception):
    pass


@dataclass(frozen=True)
class Receipt:
    player: str
    speaker: str
    request_id: str

    @property
    def key(self):
        return f"turn:{self.player}:{self.speaker}:{self.request_id}"

    def debate_turn(self, request, message):
        # Only accept a link to a completed turn owned by this player and speaker.
        # The existing receipt _id index bounds a resume to at most three reads.
        parent = str(request.previous) if request.previous else None
        cursor = parent
        history = []
        expected = None
        while cursor:
            if len(history) >= 3:
                raise RequestConflict
            key = Receipt(self.player, self.speaker, cursor).key
            row = chat_history._collection().find_one({"_id": key})
            if not row or row.get("state") != "saved" or not row.get("debate"):
                raise RequestConflict
            info = row["debate"]
            if info["round"] >= 4 or (expected is not None and info["round"] != expected):
                raise RequestConflict
            history.append((row["user_message"], clean_reply(row["assistant_message"])))
            expected = info["round"] - 1
            cursor = info["previous"]
        if expected:
            raise RequestConflict
        return Debate(parent, history[::-1], message)

    def begin(self, message, companion, debate=None):
        mode = f"debate:{debate.previous or 'start'}:" if debate else ""
        fingerprint = hashlib.sha256(f"{mode}{companion or ''}\n{message}".encode()).hexdigest()
        try:
            chat_history._collection().insert_one({
                "_id": self.key,
                "fingerprint": fingerprint,
                "state": "pending",
                "deadline": datetime.now(timezone.utc) + timedelta(seconds=150),
            })
        except DuplicateKeyError:
            return self.resolve(fingerprint)
        return None

    def resolve(self, fingerprint=None):
        db = chat_history._collection()
        now = datetime.now(timezone.utc)
        # Fence a late first delivery before telling the user it is safe to
        # send a fresh turn. A racing insert either wins or sees this marker.
        unsaved = {"state": "unsaved", "expires_at": now + timedelta(days=7)}
        try:
            doc = db.find_one_and_update(
                {"_id": self.key}, {"$setOnInsert": unsaved},
                upsert=True, return_document=ReturnDocument.AFTER,
            )
        except DuplicateKeyError:
            doc = db.find_one({"_id": self.key})
        if fingerprint and doc.get("fingerprint", fingerprint) != fingerprint:
            raise RequestConflict
        if doc["state"] == "pending":
            expired = db.find_one_and_update(
                {"_id": self.key, "state": "pending", "deadline": {"$lte": now}},
                {"$set": unsaved}, return_document=ReturnDocument.AFTER,
            )
            doc = expired or db.find_one({"_id": self.key})
        if doc["state"] == "saved":
            return {
                "kind": "saved", "response": clean_reply(doc["assistant_message"]),
                "emotion": doc.get("emotion", "calm"), "turn_index": doc.get("turn_index"),
                "recovered": True,
                **({"debate": doc["debate"]} if doc.get("debate") else {}),
                **({"timing": doc["timing"]} if doc.get("timing") else {}),
                **({"sources": doc["sources"]} if doc.get("sources") else {}),
            }
        if doc["state"] == "fallback":
            return {
                **temporary_reply(self.speaker, doc["reason"]),
                **{key: doc[key] for key in ("timing", "sources") if key in doc},
            }
        return {"kind": doc["state"], "response": ""}

    def finish(self, fields):
        # Never overwrite a terminal result, even after a timeout or restart.
        return chat_history._collection().update_one(
            {"_id": self.key, "state": "pending"},
            {"$set": fields, "$unset": {"deadline": ""}},
        ).matched_count == 1

    def fail(self, reason, *, timing, sources=None):
        details = {"timing": timing}
        if sources:
            details["sources"] = sources
        if self.finish({
            "state": "fallback", "reason": reason, **details,
            "expires_at": datetime.now(timezone.utc) + timedelta(days=7),
        }):
            return {**temporary_reply(self.speaker, reason), **details}
        return self.resolve()
