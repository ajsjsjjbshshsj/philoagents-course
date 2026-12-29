"""Read-only primary texts and speaker-scoped sparse retrieval."""

import gzip
import hashlib
import json
import math
import re
from collections import Counter, defaultdict
from functools import lru_cache
from pathlib import Path

_CATALOG = Path(__file__).with_suffix(".json")
_STOP = set("""
the that this these those from his her have with without has are was were said would
should shall can could book source chapter passage explain example why how what when
where which who whom their then our your not into about text view and for one all
between through according first second part they does some such both only also there
than other upon very more much will been being may any its his him out but man men
""".split())


@lru_cache(maxsize=1)
def _load():
    manifest = json.loads(_CATALOG.read_bytes())
    raw = gzip.decompress(_CATALOG.with_suffix(".json.gz").read_bytes())
    if hashlib.sha256(raw).hexdigest() != manifest["sha256"]:
        raise ValueError("Unexpected primary text bundle")
    books = json.loads(raw)
    for work, parts in zip(manifest["works"], books, strict=True):
        if len(parts) != work["count"] or not parts:
            raise ValueError("Incomplete primary text")
    return manifest, books


def status():
    manifest, books = _load()
    return dict(works=len(books), passages=sum(map(len, books)), sha256=manifest["sha256"])


def passages(speaker):
    manifest, books = _load()
    for work, parts in zip(manifest["works"], books, strict=True):
        if speaker != work["speaker"] and speaker not in work.get("also", ()):
            continue
        for part in parts:
            identity = [speaker, work["source"], part["section"], part.get("page"), part["text"]]
            key = hashlib.sha256(json.dumps(identity).encode()).hexdigest()[:24]
            yield dict(**part, philosopher_id=speaker, language="en", _id=key,
                       title=work["title"], source=work["source"], authors=work["authors"],
                       recorded=work.get("recorded", False) and speaker == work["speaker"])


def _tokens(text):
    for token in re.findall(r"[a-z]{3,}", text.lower()):
        if token in _STOP:
            continue
        token = token.replace("our", "or") if token.endswith(("our", "ours")) else token
        if len(token) > 4 and token.endswith("ies"):
            token = token[:-3] + "y"
        elif len(token) > 4 and token.endswith("s") and not token.endswith(("ss", "us", "is")):
            token = token[:-1]
        yield token


def _key(row):
    return " ".join(row["text"].lower().split())


class Lexicon:
    """BM25 postings over both sampled and unsampled texts. Keep published IDs on overlap."""

    def __init__(self, rows):
        self.rows = []
        self.titles = []
        self.lengths = []
        self.postings = defaultdict(list)
        seen = set()
        for row in rows:
            key = _key(row)
            if not key or key in seen:
                continue
            seen.add(key)
            terms = Counter(_tokens(row["text"]))
            i = len(self.rows)
            for word, count in terms.items():
                self.postings[word].append((i, count))
            self.lengths.append(sum(terms.values()))
            self.titles.append(frozenset(_tokens(row["title"])))
            self.rows.append(row)
        self.average = sum(self.lengths) / max(len(self.rows), 1) or 1

    def retrieve(self, plan, dense):
        """Use the title for disambiguation only. Require independent body evidence."""
        title, _, words = plan[:512].rpartition("|")
        title_terms = set(_tokens(title))
        terms = list(dict.fromkeys(_tokens(words)))[:18]
        scores, matches = Counter(), Counter()
        n = len(self.rows)
        for pos, word in enumerate(terms):
            posting = self.postings.get(word)
            if not posting:
                continue
            idf = math.log((n + 1) / (len(posting) + 0.5))
            for i, freq in posting:
                norm = 1.2 * (0.25 + 0.75 * self.lengths[i] / self.average)
                scores[i] += idf * freq * 2.2 / (freq + norm) * (1.3 if pos < 4 else 1)
                matches[i] += 1

        def same_work(tokens):
            return title_terms and len(title_terms & tokens) >= 0.6 * len(title_terms)

        supported = [i for i in scores if matches[i] >= 2]
        if not supported:
            return dense
        in_book = [i for i in supported if same_work(self.titles[i])]
        semantic = {_key(row) for row, _ in dense}
        for i in supported:
            if _key(self.rows[i]) in semantic:
                scores[i] *= 1.4
        ranked = sorted(in_book or supported, key=scores.get, reverse=True)
        # Dense scores and BM25 scores are on different scales. Interleave
        # their top results, skipping duplicates and weak secondary hits.
        candidates = [(self.rows[ranked[0]], scores[ranked[0]])]
        semantic_hits = [(row, score) for row, score in dense
                         if not in_book or same_work(set(_tokens(row["title"])))]
        candidates.extend(semantic_hits[:1])
        candidates.extend((self.rows[i], scores[i]) for i in ranked[1:3]
                          if scores[i] >= scores[ranked[0]] * 0.55)
        candidates.extend(semantic_hits[1:])
        selected = {}
        for row, score in candidates:
            selected.setdefault(_key(row), (row, score))
        return list(selected.values())[:3]
