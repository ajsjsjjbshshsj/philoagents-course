"""Build a compact BGE-M3 index. Only the offline builder requires torch."""
import argparse
import gzip
import hashlib
import json
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "src/philoagents/application/rag"


def vectors(model_path, texts, device):
    import torch
    from transformers import AutoModel, AutoTokenizer

    tok = AutoTokenizer.from_pretrained(model_path, local_files_only=True)
    model = AutoModel.from_pretrained(model_path, local_files_only=True).eval()
    if device == "cuda":
        model.half()
    model.to(device)
    order = sorted(range(len(texts)), key=lambda i: len(texts[i]))
    output = np.empty((len(order), 1024), dtype=np.float32)
    with torch.inference_mode():
        for start in range(0, len(order), 12):
            batch = order[start:start + 12]
            tokens = tok([texts[i] for i in batch], return_tensors="pt", padding=True,
                         max_length=512, truncation=True).to(device)
            cls = model(**tokens).last_hidden_state[:, 0].float()
            output[batch] = torch.nn.functional.normalize(cls, dim=1).cpu().numpy()
            if start % 600 == 0:
                print(start, "/", len(order), flush=True)
    return output


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--model", type=Path, default=ROOT / ".knowledge-cache/models/bge-m3")
    cli.add_argument("--device", default="cuda")
    cli.add_argument("--bundle", choices=("library", "chapters"), default="library")
    cli.add_argument("--windows", action="store_true", help="Also encode two overlapping spans of long passages")
    options = cli.parse_args()
    catalog = OUTPUT / (options.bundle + ".json")
    meta = json.loads(catalog.read_bytes())
    raw = gzip.decompress(catalog.with_suffix(".json.gz").read_bytes())
    if hashlib.sha256(raw).hexdigest() != meta["sha256"]:
        raise ValueError("Text checksum mismatch")
    texts = [part["text"] for book in json.loads(raw) for part in book]
    lengths = [i for i, text in enumerate(texts) if len(text) > 590] if options.windows else []
    spans = []
    for i in lengths:
        size = min(590, (len(texts[i]) + 150) // 2)
        spans.extend([texts[i][:size], texts[i][-size:]])
    matrix = vectors(options.model, texts + spans, options.device)
    peaks = np.max(np.abs(matrix), axis=1, keepdims=True)
    if not np.isfinite(peaks).all() or not peaks.min() > 0:
        raise ValueError("Invalid vector")
    # Per-row scales cancel out when the runtime normalizes the rows.
    quantized = np.rint(127 * matrix / peaks).astype(np.int8)
    data = quantized[:len(texts)].tobytes()
    meta.pop("windows", None)
    if spans:
        windows = quantized[len(texts):].tobytes()
        catalog.with_suffix(".windows.i8").write_bytes(windows)
        meta["windows"] = dict(rows=len(spans), sha256=hashlib.sha256(windows).hexdigest(),
                               textSHA256=meta["sha256"])
    meta["vectors"] = dict(model="BAAI/bge-m3", dimension=1024, rows=len(texts),
                           textSHA256=meta["sha256"], sha256=hashlib.sha256(data).hexdigest())
    catalog.with_suffix(".i8").write_bytes(data)
    catalog.write_text(json.dumps(meta, indent=2, ensure_ascii=False) + "\n", encoding="utf8")


if __name__ == "__main__":
    main()
