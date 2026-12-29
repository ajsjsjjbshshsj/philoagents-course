# Continuous sections and passage scoring

Production builds fetch the editions listed in `src/philoagents/application/rag/chapters.json`. The manifest pins PDF bytes, extracted passages, and the matching int8 BGE-M3 vectors. The extracted supplement stays out of Git. It spans the two linked Phenomenology selections, the Newton anthology, the 24 linked General Theory chapters and the specified sections of four papers. The Newton anthology omits portions of the Principia. Adjacent passages within a supplied section do not imply a complete edition.

For an offline development session, first use Python 3.11 with the locked dependencies to prepare the local files.

The expanded supplement also includes the [Jowett Republic](https://classics.mit.edu/Plato/republic.html) books I, II, IV and VI–X. Book V is already in the base catalog. The retrieved book III ended mid-sentence and was excluded. The [Capital I](https://www.marxists.org/archive/marx/works/1867-c1/ch14.htm) selection adds chapters 12–15 and 25. Scan-specific errata in the builder use a second OCR pass on the pinned EDVAC PDF. Mathematical notation and transcription still require human review.

The ranker now compares up to five distinct spans of at most 192 tokens including the question. The full passages feed the answer step. A source decision uses [JSON object mode](https://help.aliyun.com/zh/model-studio/qwen-structured-output) with an application-side check of its status, passage number and excerpt. This proves a text match only. A model can still draw a false inference from a real passage.

```sh
python tools/build_chapters.py --cache .knowledge-cache/chapters
python tools/fetch_ranker.py .knowledge-cache/mmarco
export PHILO_RERANK_DIR="$PWD/.knowledge-cache/mmarco"
```

For an intentional edition change review the extraction with `--update`, then rerun `tools/encode_library.py --bundle chapters` with the offline BGE-M3 model before publishing the pair. Build failures on a changed edition are intentional. Runtime never fetches documents or weights. Local development without the optional files retains the base catalog and a hybrid-only ranking path.

The production scorer uses the [Apache-2.0 mMARCO multilingual MiniLM cross-encoder](https://huggingface.co/cross-encoder/mmarco-mMiniLMv2-L12-H384-v1/tree/1427fd652930e4ba29e8149678df786c240d8825) and its published unsigned int8 AVX2 ONNX export. Inputs are the question without the work name and a candidate body. Prior-turn calibration contrasted 24 previous sets of passages with unrelated controls. The floor of −5.2 on raw logits retained the best body for each prior set, including weak analogies. Neither this score nor a matching title proves a claim. Neighbours are scored individually, and a separate answer check can still abstain. Health and timing expose versions and counts without query or embedding logs.
