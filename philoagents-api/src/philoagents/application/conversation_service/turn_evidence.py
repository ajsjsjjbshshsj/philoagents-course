"""Turn-local timing and public reference labels, never prompts or player data."""

import re
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from time import perf_counter


@dataclass
class Evidence:
    speaker: str
    sources: list[dict] = field(default_factory=list)
    lookup_ms: int = 0
    model_ms: int = 0
    model_calls: int = 0

    def add(self, row, label):
        if row.get("philosopher_id") != self.speaker:
            return
        item = {"reference": label[:400]}
        # Only expose opaque public passage IDs, never local paths or query text.
        key = str(row.get("_id", ""))
        if re.fullmatch(r"[a-f0-9]{24}", key):
            item["passage"] = key
        if item not in self.sources and len(self.sources) < 4:
            self.sources.append(item)


_current: ContextVar[Evidence | None] = ContextVar("turn_evidence", default=None)


@contextmanager
def collect(speaker):
    evidence = Evidence(speaker)
    token = _current.set(evidence)
    try:
        yield evidence
    finally:
        _current.reset(token)


@contextmanager
def measure(stage):
    # asyncio.to_thread copies the context into the retrieval worker.
    evidence = _current.get()
    start = perf_counter()
    try:
        yield evidence
    finally:
        if evidence is not None:
            elapsed = round((perf_counter() - start) * 1000)
            if stage == "lookup":
                evidence.lookup_ms += elapsed
            elif stage == "model":
                evidence.model_calls += 1
                evidence.model_ms += elapsed
