"""Read-only event & budget repositories with strict projection and timeouts."""

from __future__ import annotations

from datetime import date
from typing import Protocol, Iterable

from pymongo import MongoClient, timeout
from pymongo.errors import PyMongoError

from .budget import read_budget_rows
from .stats_bridge import day_bounds_utc


class DataUnavailable(RuntimeError):
    """Raised when a backing data store cannot be read safely."""


class AnalyticsRepository(Protocol):
    is_demo: bool

    def fetch_events(self, start_day: date, end_day: date) -> Iterable[dict]: ...

    def fetch_budget(
        self, start_day: date, end_day: date
    ) -> tuple[dict[str, int], str | None]: ...

    def close(self) -> None: ...


# Strict allow-listed projection: never read _id, message text, IP, or arbitrary keys.
_EVENT_PROJECTION = {
    "_id": 0,
    "actor": 1,
    "visit": 1,
    "at": 1,
    "name": 1,
    "device": 1,
    "speaker": 1,
    "first_ms": 1,
    "fps": 1,
}


class MongoAnalyticsRepository:
    is_demo = False

    def __init__(
        self,
        mongo_uri: str,
        db_name: str,
        collection_name: str,
        budget_db_path: str,
        timeout_ms: int = 5000,
    ) -> None:
        self._uri = mongo_uri
        self._db_name = db_name
        self._collection_name = collection_name
        self._budget_db_path = budget_db_path
        self._timeout_ms = timeout_ms
        self._client: MongoClient | None = None

    def _get_collection(self):
        if not self._uri:
            raise DataUnavailable("未配置只读 MongoDB 连接")
        if self._client is None:
            self._client = MongoClient(
                self._uri,
                appname="philoagents-admin-ro",
                serverSelectionTimeoutMS=self._timeout_ms,
                connectTimeoutMS=self._timeout_ms,
                socketTimeoutMS=self._timeout_ms,
                maxPoolSize=2,
                retryWrites=False,
                readPreference="secondaryPreferred",
            )
        return self._client[self._db_name][self._collection_name]

    def fetch_events(self, start_day: date, end_day: date) -> Iterable[dict]:
        start_utc, end_utc = day_bounds_utc(start_day, end_day)
        try:
            col = self._get_collection()
            # Use the existing `at` TTL index via bounded UTC range scan + server-side timeout.
            cursor = col.find(
                {"at": {"$gte": start_utc, "$lt": end_utc}},
                _EVENT_PROJECTION,
                max_time_ms=self._timeout_ms,
                batch_size=1000,
            )
            with timeout(self._timeout_ms / 1000), cursor:
                for i, row in enumerate(cursor, 1):
                    if i > 60000:
                        raise DataUnavailable("事件数量超出本机安全限制")
                    yield row
        except PyMongoError as exc:
            raise DataUnavailable(
                f"无法读取试玩统计集合（{type(exc).__name__}）"
            ) from exc

    def fetch_budget(
        self, start_day: date, end_day: date
    ) -> tuple[dict[str, int], str | None]:
        return read_budget_rows(self._budget_db_path, start_day, end_day)

    def close(self) -> None:
        if self._client is not None:
            self._client.close()
            self._client = None


class DemoAnalyticsRepository:
    """In-memory deterministic synthetic dataset for local UI preview ONLY."""

    is_demo = True

    def __init__(self, events: list[dict], budget_rows: dict[str, int]) -> None:
        self._events = events
        self._budget = budget_rows

    def fetch_events(self, start_day: date, end_day: date) -> Iterable[dict]:
        start_utc, end_utc = day_bounds_utc(start_day, end_day)
        out = []
        for ev in self._events:
            at = ev["at"]
            if start_utc <= at < end_utc:
                out.append(ev)
        return out

    def fetch_budget(
        self, start_day: date, end_day: date
    ) -> tuple[dict[str, int], str | None]:
        s = start_day.isoformat()
        e = end_day.isoformat()
        return {k: v for k, v in self._budget.items() if s <= k <= e}, None

    def close(self) -> None:
        pass
