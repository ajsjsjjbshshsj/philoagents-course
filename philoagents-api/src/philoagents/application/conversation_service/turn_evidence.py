"""Turn-local timing and public reference labels, never prompts or player data."""

import hashlib
import re
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from time import perf_counter
from urllib.parse import urlsplit

from philoagents.domain.readings import READINGS

_PUBLIC_HOSTS = {urlsplit(note.url).netloc for note in READINGS.values()} | {
    "www.dhspriory.org", "people.csail.mit.edu", "www.cs.virginia.edu",
    "www.newtonproject.ox.ac.uk",
    "www.mit.edu", "ics.uci.edu",
    "comp.anu.edu.au", "en.wikisource.org", "github.com",
}


@dataclass
class Evidence:
    speaker: str
    sources: list[dict] = field(default_factory=list)
    lookup_ms: int = 0
    model_ms: int = 0
    model_calls: int = 0
    attempts: list[dict] = field(default_factory=list)
    rerank: dict = field(default_factory=dict)
    decision: dict = field(default_factory=dict)

    def timing(self):
        return {
            "lookup_ms": self.lookup_ms, "model_ms": self.model_ms,
            "model_calls": self.model_calls, "attempts": self.attempts,
            **({"rerank": self.rerank} if self.rerank else {}),
            **({"decision": self.decision} if self.decision else {}),
        }

    def add_reading(self, speaker, note):
        if speaker == self.speaker and READINGS.get(speaker) is note:
            self.sources.append({
                "reference": note.reference, "url": note.url, "summary": note.summary,
            })

    def add(self, row, label):
        if row.get("philosopher_id") != self.speaker:
            return
        item = {"reference": label[:400]}
        # Only expose opaque public passage IDs, never local paths or query text.
        key = str(row.get("_id", ""))
        if re.fullmatch(r"[a-f0-9]{24}", key):
            item["passage"] = key
            if row.get("text"):
                item["textSHA256"] = hashlib.sha256(row["text"].encode("utf-8")).hexdigest()
        url = row.get("source") or ""
        if any(url.startswith(f"https://{host}/") for host in _PUBLIC_HOSTS) and "?" not in url:
            item["url"] = url
        if item not in self.sources and len(self.sources) < 5:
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
def measure(stage, *, phase="initial"):
    # asyncio.to_thread copies the context into the retrieval worker.
    evidence = _current.get()
    start = perf_counter()
    if evidence is not None and stage == "model":
        attempt = {"phase": phase, "status": "interrupted"}
        evidence.model_calls += 1
        evidence.attempts.append(attempt)
    try:
        yield evidence
        if evidence is not None and stage == "model":
            attempt["status"] = "returned"
    except TimeoutError:
        if evidence is not None and stage == "model":
            attempt["status"] = "timeout"
        raise
    except Exception:
        if evidence is not None and stage == "model":
            attempt["status"] = "error"
        raise
    finally:
        if evidence is not None:
            elapsed = round((perf_counter() - start) * 1000)
            if stage == "lookup":
                evidence.lookup_ms += elapsed
            elif stage == "model":
                attempt["ms"] = elapsed
                evidence.model_ms += elapsed
