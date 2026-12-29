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
from philoagents.domain.citation import ambiguous_excerpt, locator, work_name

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
    extra = {}
    if manifest.get("windows"):
        _, spans = window_bank(catalog)
        extra.update(windows=len(spans), windowSHA256=manifest["windows"]["sha256"])
    return dict(works=len(books), passages=sum(map(len, books)), sha256=manifest["sha256"],
                vectors=len(matrix), vectorSHA256=manifest["vectors"]["sha256"], **extra)


@lru_cache(maxsize=2)
def window_bank(catalog):
    manifest, books = _load(catalog)
    meta = manifest["windows"]
    data = catalog.with_suffix(".windows.i8").read_bytes()
    offsets = [i for i, row in enumerate(r for book in books for r in book) if len(row["text"]) > 590]
    if (meta["textSHA256"] != manifest["sha256"] or meta["rows"] != 2 * len(offsets)
            or hashlib.sha256(data).hexdigest() != meta["sha256"]):
        raise ValueError("Unmatched source windows")
    matrix = np.frombuffer(data, dtype=np.int8).reshape(meta["rows"], 1024).astype(np.float32)
    norms = np.linalg.norm(matrix, axis=1, keepdims=True)
    if not norms.min() > 0:
        raise ValueError("Empty window")
    matrix /= norms
    matrix.flags.writeable = False
    return {v: i for i, v in enumerate(offsets)}, matrix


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
            yield dict({"language": "en", **part}, philosopher_id=speaker, _id=key,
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


# The shorter excerpt determines coverage. The same cut applies to scored
# candidates and continuations, even when editions use different URLs.
def _overlaps(a, b):
    size = min(len(a), len(b))
    return size >= 45 and len(a & b) >= .35 * size


DIRECT_FLOOR = -1.5


def _score(subject, excerpts, cache):
    """Share only exact question/excerpt pairs across the two passes of one turn."""
    if cache is None:
        return reranker.logits(subject, excerpts)
    missing = list(dict.fromkeys(text for text in excerpts if (subject, text) not in cache))
    if missing:
        values = reranker.logits(subject, missing)
        if values is None:
            return None
        cache.update(((subject, text), value) for text, value in zip(missing, values, strict=True))
    return [cache[subject, text] for text in excerpts]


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
        self.windows = []
        self.following = {}
        self.locators = []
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
                self.locators.append(locator(row["title"] + " " + row.get("section", ""), classical))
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
                        if delta == 1:
                            self.following[i] = j

    @classmethod
    def from_snapshot(cls, speaker, rows, matrix):
        offsets = {r["_id"]: i for i, r in enumerate(rows)}
        extra = list(passages(speaker))
        # Prefer a continuous PDF page over isolated older excerpts of that page.
        pages = {(r["source"], r["page"]) for r in extra
                 if r["_edition"] == "chapters" and "page" in r}
        replaced = {work["replaces"] for catalog in _catalogs() for work in _load(catalog)[0]["works"]
                    if work.get("replaces") and work["speaker"] == speaker}
        entries = [r for r in [*rows, *extra] if r.get("source") not in replaced and (
            r.get("_edition") == "chapters" or (r.get("source"), r.get("page")) not in pages)]
        index = cls(entries, classical=speaker == "confucius")
        bank = {catalog.stem: vectors(catalog) for catalog in _catalogs()}
        index.matrix = np.stack([
            bank[r["_edition"]][r["_offset"]] if "_offset" in r else matrix[offsets[r["_id"]]]
            for r in index.rows
        ])
        for catalog in _catalogs():
            if not _load(catalog)[0].get("windows"):
                continue
            offsets, spans = window_bank(catalog)
            pairs = []
            for i, r in enumerate(index.rows):
                if r.get("_edition") == catalog.stem and r["_offset"] in offsets:
                    pairs.append((i, offsets[r["_offset"]]))
            if pairs:
                positions, keys = map(np.asarray, zip(*pairs))
                index.windows.append((positions, spans.reshape(-1, 2, 1024)[keys]))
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
                 question=None, diagnostics=None, probe=False, score_cache=None):
        """Rerank the union by multilingual cosine, subject, focus and local context."""
        fields = plan[:512].split("|", 2)
        title, subject, focus = (fields + ["", ""])[:3]
        if len(fields) == 1:
            title, subject = "", title
        title = work_name(question or "") or title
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
            if not in_work:
                return []
        terms, matched = self._sparse(subject + " " + focus)
        intent, _ = self._sparse(focus)
        cosine = {}
        windows = {}
        if query is not None:
            similarity = self.matrix @ query.astype(np.float32)
            cosine = {i: float(score) for i, score in enumerate(similarity)}
            for ids, matrix in self.windows:
                local = (matrix.reshape(-1, 1024) @ query.astype(np.float32)).reshape(-1, 2)
                for i, values in zip(ids.tolist(), local.tolist(), strict=True):
                    cosine[i] += 0.70 * max(0, max(values) - cosine[i])
                    windows[i] = int(values[1] > values[0])
        requested = locator(question or "", self.classical)
        for key, value in requested.items():
            candidates = in_work or range(len(self.rows))
            constrained = {i for i in candidates if self.locators[i].get(key) == value}
            if constrained:
                in_work = constrained
            elif self.classical or any(key in self.locators[i] for i in candidates):
                return []
        candidates = set(sorted(terms, key=terms.get, reverse=True)[:60])
        candidates.update(sorted(cosine, key=cosine.get, reverse=True)[:40])
        if scope or in_work:
            if not in_work:
                return []
            candidates = set(sorted(in_work, key=lambda i: terms[i], reverse=True)[:50])
            candidates.update(sorted(in_work, key=lambda i: cosine.get(i, 0), reverse=True)[:35])
        valid, bonus = {}, {}
        short_chapters = self.classical and re.search(r"[一-鿿]", question or "") and any(
            self.rows[i].get("language") == "zh" for i in candidates)
        best_term = max((terms[i] for i in candidates), default=0) or 1
        best_intent = max((intent[i] for i in candidates), default=0) or 1
        for i in candidates:
            if short_chapters and ambiguous_excerpt(self.rows[i]["text"]):
                continue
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
            if self.classical and self.rows[i].get("language") == "zh" and question:
                shared_pairs = {question[j:j+2] for j in range(len(question)-1)
                                if question[j:j+2] in self.rows[i]["text"]}
                score += min(0.45, len(shared_pairs) * 0.14)
            valid[i] = score
        if not valid:
            return dense
        ranked = sorted(valid, key=lambda i: (-valid[i] - bonus.get(i, 0), i))
        if question:
            return self._checked(question, ranked, valid, bonus, limit, diagnostics,
                                 set(_tokens(subject + " " + focus)), in_work, windows, probe, score_cache)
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

    def _checked(self, question, ranked, valid, bonus, limit, diagnostics, hints, in_work, windows,
                 probe, score_cache):
        started = perf_counter()
        pool, fingerprints = [], []
        skipped = 0
        # Include a continuation in the small pool, but never without scoring it.
        nearby = [j for i in ranked[:2] for j in self.near.get(i, ())]
        def chapter(i):
            row = self.rows[i]
            return row.get("source"), row["section"].split(" — ")[0]
        # A chapter may first state the view it later refutes. Reserve a slot
        # for a separately scored argument in the same chapter, even far away.
        chapters = {chapter(i) for i in ranked[:2]}
        arguments = [i for i in ranked if chapter(i) in chapters and re.match(
            r"^(Thus|Hence|Therefore|Consequently|We conclude|It follows|In short)\b",
            self.rows[i]["text"], re.I)]
        shortlist = dict.fromkeys([*ranked[:3], *arguments[:2], *nearby, *ranked[3:16]])
        for i in shortlist:
            if self.classical and ambiguous_excerpt(self.rows[i]["text"]) and re.search("[一-鿿]", question):
                continue
            if in_work and i not in in_work:
                continue
            signature = _fingerprint(self.rows[i])
            if any(_overlaps(signature, other) for other in fingerprints):
                skipped += 1
                continue
            fingerprints.append(signature)
            pool.append(i)
            if len(pool) == (6 if hints else 8):
                break
        subject = re.sub("《[^》]+》", "", question).strip(" ，。？")
        def excerpt(i):
            body = self.rows[i]["text"]
            if i in windows:
                size = min(590, (len(body) + 150) // 2)
                return body[-size:] if windows[i] else body[:size]
            return _window(body, hints)
        if not pool:
            return []
        excerpts = [excerpt(i) for i in pool]
        reused = sum((subject or question, text) in score_cache for text in excerpts) if score_cache else 0
        # Only a convincing hit up front can bypass the planner. Weak previews
        # stop early. Strong ones still get the full context and adjacent arguments.
        count = 4 if probe else len(pool)
        scores = _score(subject or question, excerpts[:count], score_cache)
        if probe and scores is not None and len(pool) > count:
            if max(scores) >= DIRECT_FLOOR:
                more = _score(subject or question, excerpts[count:], score_cache)
                if more is None:
                    return []
                scores = [*scores, *more]
            else:
                pool = pool[:count]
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
        support = []
        if order:
            best = accepted[order[0]]
            order = [i for i in order if accepted[i] >= best - 1.05][:min(limit, 3)]
            # Follow question/answer boundaries and short page fragments. Context
            # cannot rescue a rejected anchor or cross a source/section boundary.
            def add(j):
                if j is None or j in order or j in support or len(order) + len(support) >= limit:
                    return
                if in_work and j not in in_work:
                    return
                if self.classical and ambiguous_excerpt(self.rows[j]["text"]):
                    return
                sig = _fingerprint(self.rows[j])
                for k in order + support:
                    other = _fingerprint(self.rows[k])
                    if _overlaps(sig, other):
                        return
                support.append(j)
            for i in order:
                if self.rows[i]["text"].rstrip().endswith(("?", "？")):
                    add(self.following.get(i))
            following = self.following.get(order[0])
            if following is not None and len(self.rows[following]["text"]) < 160:
                add(following)
                add(self.following.get(following))
            for j in arguments[:2]:
                if j in accepted and accepted[j] >= best - 1.5:
                    add(j)
            for i in order[:2]:
                if len(order) + len(support) >= 4:
                    break
                add(self.following.get(i))
            order.extend(support)
        if diagnostics is not None:
            diagnostics.update(evaluated=len(scores), deduplicated=skipped, scoped=bool(in_work),
                               selected=len(order), floor=-5.2,
                               best_logit=round(max(scores), 3), adjacent=len(support), reused=reused,
                               lead_logit=round(scores[pool.index(order[0])], 3) if order else None,
                               windows=sum(i in windows for i in pool),
                               ms=round(1000 * (perf_counter() - started)))
        return [(self.rows[i], accepted.get(i, 0.0)) for i in order]
