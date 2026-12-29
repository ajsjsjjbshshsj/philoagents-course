"""Read-only primary texts and speaker-scoped sparse retrieval."""

import gzip
import hashlib
import json
import math
import re
import unicodedata
from collections import Counter, defaultdict
from functools import lru_cache
from pathlib import Path
from time import perf_counter

import numpy as np

from philoagents.application.rag import reranker

_CATALOG = Path(__file__).with_suffix(".json")
_STOP = set("""
the that this these those from his her have with without has are was were said would
should shall can could book source chapter passage explain example why how what when
where which who whom their then our your not into about text view and for one all
between through according first second part they does some such both only also there
than other upon very more much will been being may any its his him out but man men
""".split())


def _catalogs():
    yield _CATALOG
    extra = _CATALOG.with_name("chapters.json")
    if extra.with_suffix(".json.gz").is_file():
        yield extra


@lru_cache(maxsize=2)
def _load(catalog=_CATALOG):
    manifest = json.loads(catalog.read_bytes())
    raw = gzip.decompress(catalog.with_suffix(".json.gz").read_bytes())
    if hashlib.sha256(raw).hexdigest() != manifest["sha256"]:
        raise ValueError("Unexpected primary text bundle")
    books = json.loads(raw)
    for work, parts in zip(manifest["works"], books, strict=True):
        if len(parts) != work["count"] or not parts:
            raise ValueError("Incomplete primary text")
    return manifest, books


def status():
    core, *extra = map(_summary, _catalogs())
    if extra:
        core["chapters"] = extra[0]
    return core


def _summary(catalog):
    manifest, books = _load(catalog)
    matrix = vectors(catalog)
    return dict(works=len(books), passages=sum(map(len, books)), sha256=manifest["sha256"],
                vectors=len(matrix), vectorSHA256=manifest["vectors"]["sha256"])


@lru_cache(maxsize=2)
def vectors(catalog=_CATALOG):
    manifest, books = _load(catalog)
    meta = manifest["vectors"]
    data = catalog.with_suffix(".i8").read_bytes()
    if (meta["model"] != "BAAI/bge-m3" or meta["dimension"] != 1024
            or meta["rows"] != sum(map(len, books)) or meta["textSHA256"] != manifest["sha256"]
            or hashlib.sha256(data).hexdigest() != meta["sha256"]):
        raise ValueError("Primary text index does not match edition")
    matrix = np.frombuffer(data, dtype=np.int8).reshape(meta["rows"], 1024).astype(np.float32)
    norms = np.linalg.norm(matrix, axis=1, keepdims=True)
    if not norms.min() > 0:
        raise ValueError("Empty source vector")
    matrix /= norms
    matrix.flags.writeable = False
    return matrix


def passages(speaker):
    for catalog in _catalogs():
        yield from _passages(catalog, speaker)


def _passages(catalog, speaker):
    manifest, books = _load(catalog)
    offset = 0
    for work, parts in zip(manifest["works"], books, strict=True):
        start = offset
        offset += len(parts)
        if speaker != work["speaker"] and speaker not in work.get("also", ()):
            continue
        for i, part in enumerate(parts):
            identity = [speaker, work["source"], part["section"], part.get("page"), part["text"]]
            key = hashlib.sha256(json.dumps(identity).encode()).hexdigest()[:24]
            yield dict(**part, philosopher_id=speaker, language="en", _id=key,
                       _edition=catalog.stem, _offset=start + i, _position=None if work.get("selections") else i,
                       title=work["title"], source=work["source"], authors=work.get("authors"),
                       recorded=work.get("recorded", False) and speaker == work["speaker"])


_STOP.update("an or to if by in of as is be it on at up do we no he us my so me go".split())


def _tokens(text):
    plain = unicodedata.normalize("NFKD", text.casefold()).encode("ascii", "ignore").decode()
    for token in re.findall(r"[a-z]{2,}|[0-9]+", plain.replace("'", "")):
        if token in _STOP:
            continue
        token = token.replace("our", "or") if token.endswith(("our", "ours")) else token
        if len(token) > 4 and token.endswith("ies"):
            token = token[:-3] + "y"
        elif len(token) > 4 and token.endswith("s") and not token.endswith(("ss", "us", "is")):
            token = token[:-1]
        yield token


def _terms(text, classical):
    """Fold old transcription initials only within romanized Chinese sources."""
    for word in _tokens(text):
        if classical:
            word = re.sub(r"^tsze$", "zi", word)
            word = re.sub(r"^ts(?=[aeiou])", "z", word)
            word = re.sub(r"^(?:ch|k)(?=i[ua])", "q", word)
            word = re.sub(r"^(?:j|z)(?=an$)", "r", word)
            word = re.sub(r"^hs(?=i)", "x", word)
        yield word


def _key(row):
    return " ".join(row["text"].lower().split())


def _fingerprint(row):
    # Ignore OCR spaces and line breaks. A partial overlap can consume a full slot.
    body = re.sub(r"[\W_]", "", _key(row))
    return {body[i:i+12] for i in range(len(body)-11)}


def _window(text, hints):
    if len(text) <= 590:
        return text
    # Choose a focused span for expensive scoring. Return full text to the reader.
    starts = [0, 240, max(0, len(text) - 590)]
    return max((text[i:i+590] for i in starts),
               key=lambda part: len(hints.intersection(_tokens(part))))


def _work(words):
    return {w for w in _tokens(words) if len(w) >= 3 and w not in {
        "vol", "volume", "draft", "edition", "translated", "report", "introduction",
    }}


class Lexicon:
    """BM25 postings over both sampled and unsampled texts. Keep published IDs on overlap."""

    def __init__(self, rows, classical=False):
        self.rows, self.titles, self.lengths = [], [], []
        self.postings = defaultdict(list)
        self.classical = classical
        self.positions = {}
        self.matrix = None
        indices = {}
        for row in rows:
            key = _key(row)
            if not key:
                continue
            i = indices.get(key)
            if i is None:
                i = indices[key] = len(self.rows)
                terms = Counter(_terms(row["text"], classical))
                for word, count in terms.items():
                    self.postings[word].append((i, count))
                self.lengths.append(sum(terms.values()))
                self.titles.append(frozenset(_tokens(row["title"])))
                self.rows.append(row)
            # Published IDs survive an exact overlap with the supplement.
            if row.get("_position") is not None and self.rows[i].get("source") == row["source"]:
                self.positions[(row.get("_edition"), row["source"], row["_position"])] = i
        self.average = sum(self.lengths) / max(len(self.rows), 1) or 1
        self.near = defaultdict(list)
        for (edition, source, pos), i in self.positions.items():
            for delta in (-1, 1):
                j = self.positions.get((edition, source, pos + delta))
                if j is not None and i != j and self.rows[i]["section"] == self.rows[j]["section"]:
                    a, b = self.rows[i].get("page"), self.rows[j].get("page")
                    if not (a and b and abs(a - b) > 1) and j not in self.near[i]:
                        self.near[i].append(j)

    @classmethod
    def from_snapshot(cls, speaker, rows, matrix):
        offsets = {r["_id"]: i for i, r in enumerate(rows)}
        extra = list(passages(speaker))
        # Prefer a continuous PDF page over isolated older excerpts of that page.
        pages = {(r["source"], r["page"]) for r in extra
                 if r["_edition"] == "chapters" and "page" in r}
        entries = [r for r in [*rows, *extra] if r.get("_edition") == "chapters"
                   or (r.get("source"), r.get("page")) not in pages]
        index = cls(entries, classical=speaker == "confucius")
        bank = {catalog.stem: vectors(catalog) for catalog in _catalogs()}
        index.matrix = np.stack([
            bank[r["_edition"]][r["_offset"]] if "_offset" in r else matrix[offsets[r["_id"]]]
            for r in index.rows
        ])
        return index

    def _sparse(self, words):
        scores = Counter()
        matched = defaultdict(set)
        for word in list(dict.fromkeys(_terms(words, self.classical)))[:22]:
            posting = self.postings.get(word)
            if not posting:
                continue
            idf = math.log((len(self.rows) + 1) / (len(posting) + 0.5))
            for i, freq in posting:
                norm = 1.2 * (0.25 + 0.75 * self.lengths[i] / self.average)
                scores[i] += idf * freq * 2.2 / (freq + norm)
                matched[i].add(word)
        return scores, matched

    def retrieve(self, plan, dense, *, query=None, minimum=0.45, limit=5,
                 question=None, diagnostics=None):
        """Rerank the union by multilingual cosine, subject, focus and local context."""
        fields = plan[:512].split("|", 2)
        title, subject, focus = (fields + ["", ""])[:3]
        if len(fields) == 1:
            title, subject = "", title
        title_terms = set(_tokens(title))
        scope = _work(title) if question and question.count("《") == 1 else set()
        in_work = set()
        if scope:
            overlaps = {}
            for i, row in enumerate(self.rows):
                if row.get("source", "").startswith("https://plato.stanford.edu"):
                    continue
                common = scope & self.titles[i]
                if common and len(common) >= 0.5 * len(scope):
                    overlaps[i] = len(common)
            best = max(overlaps.values(), default=0)
            in_work = {i for i, size in overlaps.items() if size == best}
        terms, matched = self._sparse(subject + " " + focus)
        intent, _ = self._sparse(focus)
        cosine = {}
        if query is not None:
            similarity = self.matrix @ query.astype(np.float32)
            cosine = {i: float(score) for i, score in enumerate(similarity)}
        candidates = set(sorted(terms, key=terms.get, reverse=True)[:60])
        candidates.update(sorted(cosine, key=cosine.get, reverse=True)[:40])
        if scope:
            if not in_work:
                return []
            candidates = set(sorted(in_work, key=lambda i: terms[i], reverse=True)[:50])
            candidates.update(sorted(in_work, key=lambda i: cosine.get(i, 0), reverse=True)[:35])
        valid, bonus = {}, {}
        best_term = max((terms[i] for i in candidates), default=0) or 1
        best_intent = max((intent[i] for i in candidates), default=0) or 1
        for i in candidates:
            neighbours = self.near.get(i, ())
            shared = set(matched.get(i, ()))
            for j in neighbours:
                shared.update(matched.get(j, ()))
            sparse = terms[i] / best_term
            aim = intent[i] / best_intent
            semantic = cosine.get(i, 0)
            # One accidental keyword, a book title or a weak nearest neighbour
            # cannot establish a match. Allow split names across adjacent text.
            if semantic < max(minimum, 0.52) and (not terms[i] or len(shared) < 2
                                                 or (cosine and len(shared) < 3 and semantic < minimum - 0.08)):
                continue
            if focus and not aim and semantic < minimum and len(shared) < 4:
                continue
            support = max((terms[j] / best_term for j in neighbours), default=0)
            score = (semantic - minimum) * 3.5 + 0.32 * sparse + 0.36 * aim + 0.09 * support
            if not cosine:
                score = sparse + 0.5 * aim
            if title_terms and len(title_terms & self.titles[i]) >= 0.6 * len(title_terms):
                bonus[i] = 0.16
            if self.rows[i].get("source", "").startswith("https://plato.stanford.edu"):
                score -= 0.04
            valid[i] = score
        if not valid:
            return dense
        ranked = sorted(valid, key=lambda i: (-valid[i] - bonus.get(i, 0), i))
        if question:
            return self._checked(question, ranked, valid, bonus, limit, diagnostics,
                                 set(_tokens(subject + " " + focus)), in_work)
        first = ranked[0]
        if cosine and valid[first] < 0.10:
            return []
        order = [first, *self.near.get(first, ())]
        # The leading passage and its two immediate neighbours come first.
        # Keep a second argument if it is competitive, with space for context.
        for i in ranked[1:]:
            if len(order) >= limit or valid[i] < valid[first] - 0.34:
                break
            if i not in order:
                order.append(i)
                order.extend(j for j in sorted(self.near.get(i, ()),
                                               key=lambda j: -valid.get(j, 0)) if j not in order)
        selected = {}
        for i in order:
            selected.setdefault(_key(self.rows[i]), (self.rows[i], valid.get(i, 0)))
        for row, score in dense:
            selected.setdefault(_key(row), (row, score))
        return list(selected.values())[:limit]

    def _checked(self, question, ranked, valid, bonus, limit, diagnostics, hints, in_work):
        started = perf_counter()
        pool, fingerprints = [], []
        skipped = 0
        # Include a continuation in the small pool, but never without scoring it.
        nearby = sorted(self.near.get(ranked[0], ()), key=lambda j: -valid.get(j, 0))
        shortlist = dict.fromkeys([*ranked[:3], *nearby, *ranked[3:14]])
        for i in shortlist:
            if in_work and i not in in_work:
                continue
            signature = _fingerprint(self.rows[i])
            if len(signature) >= 45 and any(
                len(other) >= 45 and len(signature & other) >= 0.65 * min(len(signature), len(other))
                for other in fingerprints
            ):
                skipped += 1
                continue
            fingerprints.append(signature)
            pool.append(i)
            if len(pool) == 5:
                break
        subject = re.sub("《[^》]+》", "", question).strip(" ，。？")
        scores = reranker.logits(subject or question, [_window(self.rows[i]["text"], hints) for i in pool])
        if scores is None:
            # Development without weights still requires independent body support.
            return [(self.rows[i], valid[i]) for i in pool if valid.get(i, 0) >= 0.10][:min(limit, 3)]
        accepted = {}
        for i, logit in zip(pool, scores, strict=True):
            # Calibrated on prior turns vs unrelated bodies. A marginal match
            # needs corroboration by the original sparse/dense retrieval.
            base = valid.get(i, 0.0)
            if logit < -5.2 or (logit < -4.5 and base < 0.35):
                continue
            if i not in valid and logit < -2.5:
                continue
            accepted[i] = 0.65 * base + 0.16 * logit + bonus.get(i, 0)
        order = sorted(accepted, key=accepted.get, reverse=True)
        if order:
            best = accepted[order[0]]
            order = [i for i in order if accepted[i] >= best - 1.05][:min(limit, 3)]
        if diagnostics is not None:
            diagnostics.update(evaluated=len(scores), deduplicated=skipped, scoped=bool(in_work),
                               selected=len(order), floor=-5.2,
                               best_logit=round(max(scores), 3),
                               ms=round(1000 * (perf_counter() - started)))
        return [(self.rows[i], accepted[i]) for i in order]
