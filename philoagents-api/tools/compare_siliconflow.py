"""Compare local and hosted BGE-M3 on the same read-only English snapshots."""

import argparse
import json
import os
import re
import time
from unittest.mock import patch

import httpx
import numpy as np
from dotenv import dotenv_values
from pymongo import MongoClient

from compare_embeddings import ROOT, digest, probes, snapshot, unit

MODEL = "BAAI/bge-m3"
URL = "https://api.siliconflow.cn/v1/embeddings"
FOLDER = ROOT / ".knowledge-cache" / "ab-siliconflow"


def key():
    name = "SILICONFLOW_API_KEY"
    return os.getenv(name) or dotenv_values(
        os.getenv("AB_ENV_FILE", ROOT / ".env")
    ).get(name)


def request(client, text):
    start = time.perf_counter()
    for attempt in range(5):
        try:
            response = client.post(
                URL, json={"model": MODEL, "input": text, "encoding_format": "float"}
            )
            if response.status_code == 200:
                payload = response.json()
                data = payload["data"]
                if (
                    len(data) != 1
                    or data[0].get("index", 0) != 0
                    or payload.get("model", MODEL) != MODEL
                ):
                    raise ValueError("Unexpected SiliconFlow response")
                vector = unit(data[0]["embedding"])
                return vector, time.perf_counter() - start, attempt
            if response.status_code not in (408, 429, 500, 502, 503, 504):
                raise RuntimeError(f"SiliconFlow HTTP {response.status_code}")
        except httpx.TransportError:
            pass
        if attempt < 4:
            time.sleep(2**attempt)
    raise RuntimeError("SiliconFlow retry limit reached")


def encode_local(e, text):
    start = time.perf_counter()
    vector = e.encode([text])[0]
    elapsed = time.perf_counter() - start
    return unit(vector), elapsed, 0


def benchmark(db, provider):
    from philoagents.application.rag import english as e

    ids = snapshot(db)
    index = e.read_index(db)
    if {k: sorted(r["_id"] for r in rows) for k, (rows, _) in index.items()} != {
        k: sorted(v) for k, v in ids.items()
    }:
        raise ValueError("Incomplete BGE-M3 snapshot")
    qlist = probes()
    texts = list(dict.fromkeys(q["query"][:512] for q in qlist))
    print(
        provider,
        sum(map(len, ids.values())),
        "documents",
        len(texts),
        "unique questions",
        flush=True,
    )
    with httpx.Client(
        headers={"Authorization": "Bearer " + key()} if provider == "cloud" else {},
        timeout=20,
    ) as client:

        def run(t):
            if provider == "cloud":
                return request(client, t)
            return encode_local(e, t)

        warm = run("你好，今天聊什么？")[1]
        vectors = {}
        elapsed = []
        retries = []
        for i, text in enumerate(texts, 1):
            v, sec, n = run(text)
            vectors[text] = v
            elapsed.append(sec)
            retries.append(n)
            if i % 40 == 0:
                print(provider, i, flush=True)
        anchors = {}
        if provider == "cloud":
            # Re-embed two public excerpts per character, never player messages.
            for speaker, (rows, matrix) in index.items():
                for i in sorted(range(len(rows)), key=lambda j: rows[j]["_id"])[:2]:
                    row = rows[i]
                    v, _, _ = run(row["section"] + "\n" + row["text"])
                    anchors[row["_id"]] = [
                        speaker,
                        float(v @ unit(matrix[i])),
                        bool(np.argmax(matrix @ v) == i),
                    ]
    results = []
    with patch.object(e, "_index", index):
        for q in qlist:
            text = q["query"][:512]
            vector = vectors[text]
            rows, matrix = index[q["speaker"]]
            scores = matrix @ vector
            raw = [rows[i] for i in np.argsort(-scores)[:2]]
            with patch.object(e, "encode", return_value=vector[None, :]):
                ranked = [r for r, _ in e.search(q["speaker"], text)]
            result = {}
            for label, items in (("raw", raw), ("game", ranked)):
                assert all(r["philosopher_id"] == q["speaker"] for r in items)
                result[label] = [
                    [r["_id"], bool(re.search(q["terms"], r["text"], re.I))]
                    for r in items
                ]
            results.append(result)
    if snapshot(db) != ids:
        raise ValueError("Snapshot changed during evaluation")
    stamp = digest(
        json.dumps([ids, qlist, e.settings.ENGLISH_MIN_SCORE], sort_keys=True)
    )
    np.savez_compressed(
        FOLDER / (provider + ".npz"),
        vectors=np.stack(list(vectors.values())),
        stamp=stamp,
    )
    data = dict(
        stamp=stamp,
        warm=warm,
        elapsed=elapsed,
        retries=retries,
        anchors=anchors,
        results=results,
    )
    (FOLDER / (provider + ".json")).write_text(json.dumps(data))
    summary(provider, data)


def summary(name, data):
    print(
        name,
        "first call ms",
        round(data["warm"] * 1000),
        "P50/P95 ms",
        np.round(np.percentile(data["elapsed"], [50, 95]) * 1000, 2),
        "retries",
        sum(data["retries"]),
    )
    for everyday in [False, True]:
        sample = [
            r
            for q, r in zip(probes(), data["results"], strict=True)
            if (q["group"] == "everyday_queries") == everyday
        ]
        for mode in ["raw", "game"]:
            print(
                name,
                len(sample),
                mode,
                "returned/top1/top2",
                sum(bool(r[mode]) for r in sample),
                *[sum(any(v for _, v in r[mode][:k]) for r in sample) for k in (1, 2)],
            )


def report():
    data = []
    vectors = []
    for provider in ("local", "cloud"):
        d = json.loads((FOLDER / (provider + ".json")).read_bytes())
        with np.load(FOLDER / (provider + ".npz"), allow_pickle=False) as arr:
            if str(arr["stamp"]) != d["stamp"]:
                raise ValueError("Inconsistent results")
            vectors.append(arr["vectors"])
        data.append(d)
        summary(provider, d)
    a, b = data
    if a["stamp"] != b["stamp"]:
        raise ValueError("Re-run against the same index, probes and threshold")
    sims = np.sum(vectors[0] * vectors[1], axis=1)
    print("Query cosine min/p05/median", np.percentile(sims, [0, 5, 50]))
    anchors = list(b["anchors"].values())
    print(
        "Document cosine min/p05/median",
        np.percentile([v[1] for v in anchors], [0, 5, 50]),
    )
    print("Self retrieval", sum(v[2] for v in anchors), "/", len(anchors))
    for mode in ("raw", "game"):
        items = [
            ([h[0] for h in x[mode]], [h[0] for h in y[mode]])
            for x, y in zip(a["results"], b["results"], strict=True)
        ]
        matched = [(x, y) for x, y in items if x or y]
        print(
            mode,
            "nonempty on either",
            len(matched),
            "same first",
            sum(x[:1] == y[:1] for x, y in matched),
            "same top two unordered",
            sum(set(x) == set(y) for x, y in matched),
        )
        for i, (x, y) in enumerate(items, 1):
            if x[:1] != y[:1]:
                print("changed", mode, i, x[:1], y[:1])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["local", "cloud", "report", "both"])
    args = parser.parse_args()
    FOLDER.mkdir(exist_ok=True, parents=True)
    if args.mode in ("cloud", "both") and not key():
        parser.error("Set SILICONFLOW_API_KEY in the environment or AB_ENV_FILE")
    if args.mode != "report":
        with MongoClient(os.environ["MONGO_URI"]) as mongo:
            for mode in ["local", "cloud"] if args.mode == "both" else [args.mode]:
                benchmark(mongo[os.environ["MONGO_DB_NAME"]], mode)
    if args.mode in ("both", "report"):
        report()


if __name__ == "__main__":
    main()
