"""Opt-in, pseudonymous 3D trial events. Never accept arbitrary metadata."""

import hashlib
import hmac
from datetime import datetime, timezone
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, UUID4, model_validator
from pymongo.errors import DuplicateKeyError

from philoagents.config import settings
from philoagents.domain.cast import PORTRAITS
from philoagents.infrastructure.mongo.database import get_database


class Event(BaseModel):
    model_config = ConfigDict(extra="forbid")
    event_id: UUID4
    visit: UUID4
    name: Literal[
        "enter",
        "opened",
        "reply",
        "failure",
        "card",
        "save_click",
        "share_click",
        "share_resolved",
        "fps",
    ]
    device: Literal["touch", "desktop"]
    speaker: str | None = Field(default=None, max_length=32)
    first_ms: int | None = Field(default=None, strict=True, ge=0, le=120000)
    fps: int | None = Field(default=None, strict=True, ge=0, le=360)

    @model_validator(mode="after")
    def check_fields(self):
        if self.name in {"opened", "reply", "failure"}:
            if self.speaker not in PORTRAITS:
                raise ValueError("Unknown portrait")
        elif self.speaker is not None:
            raise ValueError("Unexpected portrait")
        if (self.name == "fps") != (self.fps is not None):
            raise ValueError("Unexpected frame rate")
        if self.name != "reply" and self.first_ms is not None:
            raise ValueError("Unexpected timing")
        return self


def collection():
    return get_database()["trial_events"]


def prepare():
    if not settings.auth_enabled:
        raise RuntimeError("Analytics requires authenticated sessions")
    table = collection()
    table.create_index("at", expireAfterSeconds=30 * 86400)
    table.create_index([("actor", 1), ("at", 1)])


def document(player_id, event):
    actor = hmac.new(
        settings.SESSION_SECRET.encode(),
        f"trial-v1:{player_id}".encode(),
        hashlib.sha256,
    ).hexdigest()
    fields = event.model_dump(
        mode="json", exclude_none=True, exclude={"event_id", "visit"}
    )
    return {
        "_id": f"{actor}:{event.event_id}",
        "actor": actor,
        "visit": str(event.visit),
        "at": datetime.now(timezone.utc),
        **fields,
    }


def record(player_id, event):
    try:
        collection().insert_one(document(player_id, event))
    except DuplicateKeyError:
        pass
