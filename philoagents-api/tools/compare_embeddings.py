"""Offline A/B. Only the build/query commands contact DashScope. No game writes."""

import argparse
import os
import json
import time
import hashlib
import re
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor, as_completed

import httpx
import numpy as np
from dotenv import dotenv_values
from pymongo import MongoClient

ROOT = Path(__file__).resolve().parents[1]
CACHE = ROOT / ".knowledge-cache" / "ab-v4"
MODEL = "text-embedding-v4"
URL = "https://dashscope.aliyuncs.com/api/v1/services/embeddings/text-embedding/text-embedding"
COL = "portrait_english_v4_ab"
DIM = 1024


def digest(text):
    return hashlib.sha256(text.encode()).hexdigest()


def unit(vector):
    v = np.array(vector, dtype=np.float32)
    if v.shape != (DIM,) or not np.isfinite(v).all() or np.linalg.norm(v) < 1e-8:
        raise ValueError("Invalid embedding")
    return v / np.linalg.norm(v)


def remote(client, batch, kind):
    for attempt in range(6):
        start = time.perf_counter()
        try:
            r = client.post(
                URL,
                json={
                    "model": MODEL,
                    "input": {"texts": batch},
                    "parameters": {"dimension": DIM, "text_type": kind},
                },
            )
            if r.status_code == 200:
                d = r.json()
                ordered = sorted(
                    d["output"]["embeddings"], key=lambda v: v["text_index"]
                )
                if [v["text_index"] for v in ordered] != list(range(len(batch))):
                    raise ValueError("Incomplete or duplicate response")
                return (
                    [unit(v["embedding"]).tolist() for v in ordered],
                    d["usage"]["total_tokens"],
                    time.perf_counter() - start,
                )
            if r.status_code not in (408, 429, 500, 502, 503, 504):
                raise RuntimeError(
                    f"DashScope HTTP {r.status_code} {r.json().get('code')}"
                )
        except httpx.TransportError:
            pass
        time.sleep(2**attempt)
    raise RuntimeError("DashScope retries exhausted")


def snapshot(db):
    published = {
        d["_id"]: d["ids"]
        for d in db.portrait_english_active.find({"model": "BAAI/bge-m3"})
    }
    if len(published) != 12:
        raise ValueError("Expected all 12 BGE-M3 snapshots")
    return published


def connect():
    key = os.getenv("QWEN_API_KEY") or dotenv_values(
        os.getenv("AB_ENV_FILE", ROOT / ".env")
    ).get("QWEN_API_KEY")
    if not key:
        raise ValueError("Missing QWEN_API_KEY for Beijing")
    return httpx.Client(headers={"Authorization": "Bearer " + key}, timeout=35)


def build(db):
    source = snapshot(db)
    dest = db[COL]
    pending = []
    for speaker, ids in source.items():
        rows = list(
            db.portrait_english.find(
                {
                    "_id": {"$in": ids},
                    "model": "BAAI/bge-m3",
                    "philosopher_id": speaker,
                    "language": "en",
                },
                {"embedding": 0},
            )
        )
        if len(rows) != len(ids):
            raise ValueError(speaker)
        existing = {
            d["_id"]: d["hash"]
            for d in dest.find(
                {"_id": {"$in": ids}, "model": MODEL, "embedding": {"$size": DIM}},
                {"hash": 1},
            )
        }
        for row in rows:
            text = row["section"] + "\n" + row["text"]
            h = digest(text)
            if existing.get(row["_id"]) != h:
                pending.append((row["_id"], speaker, h, text))
    print("pending", len(pending), flush=True)
    tokens = done = 0
    with connect() as client, ThreadPoolExecutor(max_workers=4) as pool:

        def submit(batch):
            vectors, usage, _ = remote(client, [v[-1] for v in batch], "document")
            for (key, speaker, h, _), vector in zip(batch, vectors, strict=True):
                dest.replace_one(
                    {"_id": key},
                    dict(
                        _id=key,
                        model=MODEL,
                        philosopher_id=speaker,
                        hash=h,
                        embedding=vector,
                    ),
                    upsert=True,
                )
            return len(batch), usage

        futures = [
            pool.submit(submit, pending[i : i + 10]) for i in range(0, len(pending), 10)
        ]
        try:
            for f in as_completed(futures):
                n, t = f.result()
                tokens += t
                done += n
                if done % 400 < 10:
                    print(done, tokens, flush=True)
        except Exception:
            for f in futures:
                f.cancel()
            raise
    if source != snapshot(db):
        raise ValueError("Source changed during build")
    db[COL + "_snapshots"].replace_one(
        {"_id": "ready"}, {"_id": "ready", "model": MODEL, "ids": source}, upsert=True
    )
    print("ready", done, tokens, flush=True)


SETS = [
    "english_queries",
    "classics_queries",
    "primary_queries",
    "primary_holdout",
    "everyday_queries",
]


def probes():
    return [
        dict(q, group=name)
        for name in SETS
        for q in json.loads((ROOT / "data" / (name + ".json")).read_bytes())
    ]


def queries():
    texts = list(dict.fromkeys(q["query"][:512] for q in probes()))
    path = CACHE / "queries.json"
    results = json.loads(path.read_bytes()) if path.exists() else {}
    with connect() as client:
        for t in texts:
            if t in results:
                continue
            vectors, tokens, latency = remote(client, [t], "query")
            results[t] = dict(vector=vectors[0], tokens=tokens, seconds=latency)
            if len(results) % 25 == 0:
                print("queries", len(results), flush=True)
                path.write_text(json.dumps(results))
    path.write_text(json.dumps(results))
    print(len(results), sum(d["tokens"] for d in results.values()))


def report(out):
    from math import comb

    for title, group in [
        ("legacy", [q for q in out if q["group"] != "everyday_queries"]),
        ("everyday", [q for q in out if q["group"] == "everyday_queries"]),
    ]:
        for mode in ["raw", "game"]:
            for k in [1, 2]:

                def hit(q, label):
                    return any(h["match"] for h in q[label + "_" + mode][:k])

                a = sum(hit(q, "bge") for q in group)
                b = sum(hit(q, "v4") for q in group)
                both = sum(hit(q, "bge") and hit(q, "v4") for q in group)
                n = a + b - 2 * both
                p = min(
                    1.0, 2 * sum(comb(n, i) for i in range(min(a, b) - both + 1)) / 2**n
                )
                print(
                    title,
                    mode,
                    k,
                    len(group),
                    "BGE",
                    a,
                    "V4",
                    b,
                    "both",
                    both,
                    "only BGE",
                    a - both,
                    "only V4",
                    b - both,
                    "paired p",
                    round(p, 4),
                )
            for label in ["bge", "v4"]:
                print(label, "empty", sum(not q[label + "_" + mode] for q in group))


def evaluate(db):
    from philoagents.application.rag import english as e
    from unittest.mock import patch

    source = snapshot(db)
    ready = db[COL + "_snapshots"].find_one({"_id": "ready", "model": MODEL})
    if not ready or ready["ids"] != source:
        raise ValueError("Rebuild for changed BGE snapshot")
    bge = e.read_index(db)
    v4 = {}
    for speaker, ids in source.items():
        rows, _ = bge[speaker]
        docs = {
            r["_id"]: r
            for r in db[COL].find(
                {"_id": {"$in": ids}, "philosopher_id": speaker, "model": MODEL}
            )
        }
        if len(rows) != len(ids) or len(docs) != len(ids):
            raise ValueError(speaker)
        for r in rows:
            if docs[r["_id"]]["hash"] != digest(r["section"] + "\n" + r["text"]):
                raise ValueError("Changed passage")
        v4[speaker] = (
            rows,
            np.stack([unit(docs[r["_id"]]["embedding"]) for r in rows]),
        )
    queries = json.loads((CACHE / "queries.json").read_bytes())
    e.encode(["warm up"])
    local = {}
    out = []
    for q in probes():
        speaker = q["speaker"]
        text = q["query"][:512]
        if text not in local:
            start = time.perf_counter()
            local[text] = e.encode([text])[0], time.perf_counter() - start
        for label, index, vector in [
            ("bge", bge, local[text][0]),
            ("v4", v4, unit(queries[text]["vector"])),
        ]:
            rows, matrix = index[speaker]
            scores = matrix @ vector
            raw = [(rows[i], scores[i]) for i in np.argsort(-scores)[:2]]
            with (
                patch.object(e, "_index", index),
                patch.object(e, "encode", return_value=vector[None, :]),
            ):
                ranked = e.search(speaker, text)
                for cutoff in (0.25, 0.30, 0.35, 0.40, 0.45):
                    with patch.object(e.settings, "ENGLISH_MIN_SCORE", cutoff):
                        hits = e.search(speaker, text)
                    q[f"{label}_{cutoff:.2f}"] = [
                        bool(re.search(q["terms"], r["text"], re.I)) for r, _ in hits
                    ]
            for mode, hits in [("raw", raw), ("game", ranked)]:
                assert all(r["philosopher_id"] == speaker for r, _ in hits)
                q[label + "_" + mode] = [
                    dict(
                        id=r["_id"],
                        source=r["source"],
                        ref=e.reference(r),
                        score=float(score),
                        match=bool(re.search(q["terms"], r["text"], re.I)),
                        text=r["text"],
                    )
                    for r, score in hits
                ]
        out.append(q)
    if snapshot(db) != source:
        raise ValueError("BGE changed")
    (CACHE / "results.json").write_text(
        json.dumps(out, ensure_ascii=False), encoding="utf8"
    )
    for name, times in [
        ("bge", [v[1] for v in local.values()]),
        ("v4", [queries[t]["seconds"] for t in local]),
    ]:
        print(name, "p50/p95 ms", np.percentile(times, [50, 95]) * 1000)
    report(out)
    for label in ("bge", "v4"):
        for cutoff in (0.25, 0.30, 0.35, 0.40, 0.45):
            k = f"{label}_{cutoff:.2f}"
            for everyday in (False, True):
                sample = [
                    q[k] for q in out if (q["group"] == "everyday_queries") == everyday
                ]
                print(
                    k,
                    len(sample),
                    "returned",
                    sum(map(bool, sample)),
                    "hit",
                    sum(map(any, sample)),
                )
    for group in SETS:
        qs = [q for q in out if q["group"] == group]
        for k in ["bge_raw", "v4_raw", "bge_game", "v4_game"]:
            print(
                group,
                k,
                len(qs),
                sum(bool(q[k]) for q in qs),
                sum(bool(q[k]) and q[k][0]["match"] for q in qs),
                sum(any(h["match"] for h in q[k]) for q in qs),
            )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["build", "queries", "evaluate"])
    args = parser.parse_args()
    CACHE.mkdir(exist_ok=True, parents=True)
    if args.command == "queries":
        queries()
    else:
        db = MongoClient(os.environ["MONGO_URI"])[os.environ["MONGO_DB_NAME"]]
        (build if args.command == "build" else evaluate)(db)
