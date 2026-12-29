"""Local multilingual question/body scoring. No network and no chat-model calls."""

import os
from functools import lru_cache
from pathlib import Path
from threading import Lock

MODEL = "cross-encoder/mmarco-mMiniLMv2-L12-H384-v1"
REVISION = "1427fd652930e4ba29e8149678df786c240d8825"
WEIGHTS = "model_quint8_avx2.onnx"
FILES = {
    "tokenizer.json": "62c24cdc13d4c9952d63718d6c9fa4c287974249e16b7ade6d5a85e7bbb75626",
    "onnx/" + WEIGHTS: "6c2513767fb63d008a4377bef7a7a3555433d9436342bb53e35a3a72ffc52d4b",
}
_lock = Lock()


@lru_cache(maxsize=1)
def _load(directory):
    import onnxruntime as ort
    from tokenizers import Tokenizer

    options = ort.SessionOptions()
    options.intra_op_num_threads = options.inter_op_num_threads = 1
    options.enable_cpu_mem_arena = options.enable_mem_pattern = False
    session = ort.InferenceSession(str(directory / WEIGHTS), sess_options=options,
                                   providers=["CPUExecutionProvider"])
    tokenizer = Tokenizer.from_file(str(directory / "tokenizer.json"))
    tokenizer.enable_truncation(max_length=320)
    tokenizer.enable_padding(pad_id=tokenizer.token_to_id("<pad>") or 0)
    return tokenizer, session


def _runtime():
    directory = os.getenv("PHILO_RERANK_DIR")
    return _load(Path(directory)) if directory else None


def status():
    with _lock:
        return dict(model=MODEL, revision=REVISION, ready=_runtime() is not None,
                    sha256=FILES["onnx/" + WEIGHTS])


def logits(question, documents):
    import numpy as np

    with _lock:
        runtime = _runtime()
        if not runtime:
            return None
        tokenizer, session = runtime
        scores = []
        for start in range(0, len(documents), 2):
            pairs = [(question[:320], doc) for doc in documents[start:start + 2]]
            tokens = tokenizer.encode_batch(pairs)
            inputs = dict(input_ids=np.asarray([t.ids for t in tokens], dtype=np.int64),
                          attention_mask=np.asarray([t.attention_mask for t in tokens], dtype=np.int64))
            scores.extend(session.run(None, inputs)[0].reshape(-1).tolist())
        if len(scores) != len(documents) or not np.isfinite(scores).all():
            raise ValueError("Invalid cross-encoder result")
        return scores
