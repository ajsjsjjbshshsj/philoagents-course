"""One expiring room per player. A short Mongo lease spans the metered call."""
import asyncio
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from uuid import uuid4

from pymongo.errors import DuplicateKeyError

from philoagents.application import roundtable as rt
from philoagents.domain.temporary_reply import failure_reason
from philoagents.infrastructure.mongo.database import get_database
from philoagents.infrastructure.trial_budget import NOTICE

COLLECTION = "roundtables"


class Conflict(Exception):
    pass


@lru_cache(maxsize=1)
def collection():
    table = get_database()[COLLECTION]
    table.create_index("expires_at", expireAfterSeconds=0)
    return table


def read(owner):
    row = collection().find_one({"_id": owner})
    now = datetime.now(timezone.utc)
    if not row or row["expires_at"].replace(tzinfo=timezone.utc) <= now:
        return None, False
    busy = "until" in row and row["until"].replace(tzinfo=timezone.utc) > now
    return row.get("room"), busy


def claim(owner, room):
    now = datetime.now(timezone.utc)
    until = now + timedelta(seconds=45)
    lease = uuid4().hex
    query = {"_id": owner, "$or": [{"until": {"$exists": False}}, {"until": {"$lte": now}}]}
    if room:
        query.update({"room.revision": room["revision"], "expires_at": {"$gt": now}})
    else:
        query["$and"] = [{"$or": [{"room": {"$exists": False}}, {"expires_at": {"$lte": now}}]}]
    update = {"$set": {"lease": lease, "until": until}, "$max": {"expires_at": until}}
    if not room:
        update["$unset"] = {"room": ""}
    try:
        result = collection().update_one(query, update, upsert=room is None)
    except DuplicateKeyError as exc:
        raise Conflict from exc
    if not result.matched_count and result.upserted_id is None:
        raise Conflict
    return {"_id": owner, "lease": lease}


def finish(key, room):
    if room is None:
        collection().update_one(key, {"$unset": {"lease": "", "until": ""}})
        return
    row = {"room": room, "expires_at": datetime.now(timezone.utc) + timedelta(days=1)}
    if not collection().replace_one(key, row).matched_count:
        raise Conflict


async def handle(owner, payload, responder=rt.generate):
    room, pending = await asyncio.to_thread(read, owner)
    if payload.action == "read":
        return {"room": room, "pending": pending}
    if pending or payload.revision != (room["revision"] if room else 0):
        raise Conflict
    try:
        rt.select(room, payload)
    except ValueError as exc:
        raise Conflict from exc
    key = await asyncio.to_thread(claim, owner, room)
    updated = None
    try:
        updated = await rt.advance(room, payload, responder)
    except Exception as exc:
        reason = failure_reason(exc)
        message = NOTICE if reason == "trial_budget" else "这次回应没有记下，请稍后再试。"
        return {"room": room, "notice": message, "reason": reason}
    finally:
        await asyncio.to_thread(finish, key, updated)
    return {"room": updated}
