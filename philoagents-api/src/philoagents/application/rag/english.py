"""Speaker-scoped retrieval from English source passages, encoded locally."""

import hashlib
import re
from collections import Counter
from functools import lru_cache
from pathlib import Path
from threading import Lock

import numpy as np
from loguru import logger

from philoagents.application.conversation_service.turn_evidence import measure
from philoagents.application.rag import library, reranker
from philoagents.application.rag.siliconflow import hosted
from philoagents.config import settings
from philoagents.domain.citation import work_name
from philoagents.domain.cast import PORTRAITS
from philoagents.domain.dialogue_style import asks_for_source
from philoagents.infrastructure.mongo.database import get_database

ROOT = Path(__file__).resolve().parents[4]
CACHE = ROOT / ".knowledge-cache"
MODEL = "BAAI/bge-m3"
DIM = 1024
COLLECTION = "portrait_english"
_lock = Lock()
_index = {}
# Short acknowledgements and requests to repeat a line have no subject to look up.
_SMALL_TALK = re.compile(
    r"(?:(?:你好[呀啊]?[，,！!。\s]*)?你是谁[呀啊]?|"
    r"你好[呀啊]?|早[上安]?好?|晚上好|谢谢[你啦]?|嗯+|好[的吧]?|哈哈+|再见|下次再聊[吧啊]?|"
    r"我[也还]?不知道|[我你]?(?:刚才|刚刚|刚|上面|前面)?(?:那句[话]?|这句[话]?)?"
    r"(?:没听懂|没听清|没看懂|说了?什么|什么意思|能再说一遍吗)|hi|hello|ok)[。！？?!~～. ]*",
    re.I,
)


@lru_cache(maxsize=1)
def encoder():
    from sentence_transformers import SentenceTransformer

    path = CACHE / "models/bge-m3"
    return SentenceTransformer(
        str(path) if path.is_dir() else MODEL,
        local_files_only=True,
        device=settings.RAG_DEVICE,
    )


def encode(texts, batch_size=8):
    with _lock:
        vectors = encoder().encode(
            texts,
            batch_size=batch_size,
            show_progress_bar=False,
            normalize_embeddings=True,
        )
    vectors = np.asarray(vectors, dtype=np.float32)
    if vectors.shape != (len(texts), DIM) or not np.isfinite(vectors).all():
        raise ValueError("Expected 1024-dimensional BGE-M3 vectors")
    return vectors


def read_index(db):
    """Read one complete published snapshot per speaker. Ignore abandoned batches."""
    result = {}
    for manifest in db[COLLECTION + "_active"].find({"model": MODEL}):
        speaker = manifest["_id"]
        if speaker not in PORTRAITS:
            continue
        ids = manifest["ids"]
        rows = list(
            db[COLLECTION].find(
                {
                    "_id": {"$in": ids},
                    "philosopher_id": speaker,
                    "model": MODEL,
                    "language": "en",
                    "embedding": {"$size": DIM},
                }
            )
        )
        if not rows or len(rows) != len(ids):
            logger.warning("Incomplete English index for {}", speaker)
            continue
        # Mongo does not promise $in order. The publication manifest does.
        positions = {key: i for i, key in enumerate(ids)}
        rows.sort(key=lambda row: positions[row["_id"]])
        for i, row in enumerate(rows):
            # Selected excerpts can skip arbitrarily far within a work.
            row.update(_edition="snapshot", _position=None if "primary" in row else i)
        matrix = np.asarray([row.pop("embedding") for row in rows], dtype=np.float32)
        if np.isfinite(matrix).all():
            result[speaker] = rows, matrix
    return result


def load_index():
    global _index
    index = read_index(get_database())
    if settings.EMBEDDING_PROVIDER == "siliconflow":
        if not settings.SILICONFLOW_API_KEY.strip():
            logger.warning("SiliconFlow key missing, retrieval disabled")
    elif index:
        try:
            encoder()
        except (ImportError, OSError, ValueError, RuntimeError):
            logger.warning("Local BGE-M3 missing. Portrait retrieval disabled.")
            index = {}
    _index = index
    _lexicon.cache_clear()
    logger.info("English index loaded for {} speakers", len(index))


# Disambiguate names that also have everyday meanings. These are search terms
# only: all evidence still comes from the indexed English text.
_ALIASES = {
    "socrates": {"德尔斐": "delphi", "神谕": "oracle", "诘问法": "elenchus"},
    "plato": {"洞穴": "underground den", "理型": "forms", "哲人王": "philosopher king"},
    "aristotle": {"中道": "mean", "实践智慧": "practical wisdom"},
    "confucius": {
        "论语": "analects",
        "孝道": "filial piety",
        "刑罚": "punishments",
        "知耻": "sense of shame",
        "德行": "virtue",
        "礼治": "rules of propriety",
    },
    "newton": {
        "反射角": "angle of reflexion",
        "三棱镜": "prism",
        "万有引力": "universal gravitation",
    },
    "hegel": {"主奴": "lordship", "承认": "recognition"},
    "marx": {
        "商品拜物教": "fetishism",
        "剩余价值": "surplus value",
        "异化": "alienation",
    },
    "nietzsche": {
        "超人": "overman",
        "苦行": "ascetic",
        "虚无主义": "nihilism",
        "永恒轮回": "eternal recurrence",
        "权力意志": "will to power",
        "爱命运": "amor fati",
    },
    "turing": {"模仿游戏": "imitation game", "图灵机": "turing machine"},
    "von-neumann": {
        "零和": "zero-sum",
        "存储程序": "stored program",
        "随机数": "random numbers",
        "二进制": "binary",
        "自动机": "automata",
        "神经系统": "nervous system",
        "自我复制": "self-reproduction",
        "混合策略": "mixed strategy",
    },
    "kant": {
        "绝对命令": "categorical imperative",
        "假言命令": "hypothetical imperative",
    },
    "keynes": {
        "节俭悖论": "paradox of thrift",
        "有效需求": "effective demand",
        "公共工程": "public works",
        "流动性偏好": "liquidity preference",
        "动物精神": "animal spirits",
        "乘数": "multiplier",
        "消费倾向": "propensity to consume",
        "金本位": "gold standard",
        "非自愿失业": "involuntary unemployment",
    },
}


# Related concepts receive less weight than direct translations. Require both
# sides of a comparison when expanding a broad everyday term.
_RELATED = {
    "confucius": [
        (r"(?=.*(?:知耻|羞耻|有耻))(?=.*(?:德|礼|治理))", "punishments"),
    ],
    "nietzsche": [(r"爱(?:上|着)?(?:自己|我)?的?命运", "amor fati")],
    "newton": [(r"(?=.*反射)(?=.*角)", "angle of reflexion")],
    "keynes": [
        (r"基建|修路|修桥|基础设施", "public works"),
        (r"(?=.*(?:利率|利息))(?=.*投资)", "marginal efficiency of capital"),
    ],
    "von-neumann": [
        (r"人脑|大脑|人的记忆|神经元", "nervous system"),
    ],
}


def _select(rows, scores):
    """Keep the best match. Break close ties with evidence from nearby passages."""
    ranked = [i for i in np.argsort(-scores) if scores[i] >= settings.ENGLISH_MIN_SCORE]
    if len(ranked) < 3:
        return ranked

    def section(i):
        return rows[i].get("source"), rows[i]["section"]

    first, second = ranked[:2]
    near = [i for i in ranked[1:6] if scores[second] - scores[i] <= 0.015]
    support = Counter(section(i) for i in near)
    # A clear cluster in a different section can complement an isolated first hit.
    for i in near:
        if section(i) != section(first) and support[section(i)] >= 3:
            return [first, i]
    return [first, second]


def subject_query(query):
    """Do not embed a trailing request for reference formatting as the subject."""
    query = query.strip()
    parts = re.split(r"(?<=[?？。!！])\s*", query, maxsplit=1)
    if len(parts) == 2 and len(parts[0]) >= 6 and asks_for_source(parts[1]):
        if re.match(
            r"^(?:还?请|并请|并|麻烦)?(?:简短|简要|顺便|附上)?(?:说明|注明|标明|给出|列出|附上|引用)"
            r"|^(?:please )?(?:cite|name|give) ", parts[1], re.I
        ) and not re.search(
            r"[《「?？]", parts[1]
        ):
            return parts[0]
    return query


# Short primary texts that may fall between samples in the English index.
# These are quotations, not editorial answers. Keep the chapter in the
# reference so that even clients without expandable excerpts can locate it.
_WEIZHENG = {
    11: ("温故而知新，可以为师矣。", r"温故|复习.{0,8}新知|旧知.{0,8}新知"),
    15: ("学而不思则罔，思而不学则殆。",
         r"学而不思|思而不学|(?<![科哲数])学(?:与|和|而|、)?思(?!想)|学习.{0,8}思[考索]|思考.{0,8}学习"),
    17: ("知之为知之，不知为不知，是知也。", r"知之为知之|不知为不知"),
}


def _originals(query):
    query = query.translate(str.maketrans("學習為論語溫師舊與", "学习为论语温师旧与"))
    chapter = re.search(r"(?:(?:论语|为政|analects)[》·\s]*2[.:·]|为政[》\s]*第?)(\d+)", query, re.I)
    for number, (text, topic) in _WEIZHENG.items():
        if chapter and int(chapter[1]) != number:
            continue
        if chapter or re.search(topic, query):
            key = hashlib.sha256(f"analects:2.{number}:{text}".encode()).hexdigest()[:24]
            yield dict(_id=key, philosopher_id="confucius", language="zh",
                       title="《论语·为政》", section=f"2.{number}（原文节选）",
                       source="https://zh.wikisource.org/zh-hans/論語/為政第二", text=text)


def search(speaker, query):
    """Prefer direct chapter matches over unrelated semantic neighbours."""
    query = subject_query(query)
    if speaker == "confucius":
        originals = list(_originals(query[:512]))
        if originals:
            return [(row, 1.0) for row in originals[:2]]
    if speaker not in _index or not query or _SMALL_TALK.fullmatch(query):
        return []
    rows, matrix = _index[speaker]
    vector = _query_vector(query)
    if vector is None:
        return []
    if speaker == "von-neumann" and "chapters" in library.status():
        # The older snapshot's scan is superseded by a typeset edition.
        return _lexicon(speaker).retrieve("", [], query=vector, question=query,
                                          minimum=settings.ENGLISH_MIN_SCORE, limit=2)
    scores = matrix @ vector
    if speaker == "turing" and re.search(
        r"(?:通用|万能|万用)(?:的)?(?:图灵)?(?:机|计算机)|universal (?:turing )?machine", query, re.I
    ):
        for i, row in enumerate(rows):
            text = row["text"]
            if re.search(r"\buniversal (?:turing )?machines?\b", text, re.I):
                # Prefer the mechanism over a biographical mention.
                scores[i] += 0.14
                if re.search(r"\b(?:simulat\w*|imitat\w*|read the tables|rules of operation)\b", text, re.I):
                    scores[i] += 0.18
    terms = [
        term for alias, term in _ALIASES.get(speaker, {}).items() if alias in query
    ]
    if terms:
        match = re.compile(r"\b(" + "|".join(map(re.escape, terms)) + r")s?\b", re.I)
        for i, row in enumerate(rows):
            # A book title alone is weaker than a passage containing several
            # requested concepts. Repetitions of one term never stack.
            hits = {word.casefold() for word in match.findall(row["text"])}
            if hits:
                scores[i] += 0.12 + 0.06 * min(2, len(hits) - 1)
    for pattern, term in _RELATED.get(speaker, ()):
        if re.search(pattern, query):
            for i, row in enumerate(rows):
                if term in row["text"].casefold():
                    scores[i] += 0.065
    return [(rows[i], float(scores[i])) for i in _select(rows, scores)]


def status():
    ready = len(_index) == len(PORTRAITS)
    if settings.EMBEDDING_PROVIDER == "siliconflow":
        ready = ready and hosted.available()
    return {
        "provider": settings.EMBEDDING_PROVIDER,
        "speakers": len(_index),
        "library": library.status(),
        "reranker": reranker.status(),
        "retrieval": "ready" if ready else "degraded",
    }


def reference(row):
    """Preserve attribution for translations, coauthored studies and reported lectures."""
    labels = [row["title"]]
    if (row.get("source") or "").startswith("https://plato.stanford.edu/entries/"):
        labels.insert(0, "斯坦福哲学百科（解读）")
    if row.get("authors"):
        labels.append(row["authors"])
    if row["section"] != row["title"]:
        labels.append(row["section"])
    if row.get("page"):
        labels.append(f"PDF p. {row['page']}")
    if row.get("ocr"):
        labels.append("OCR, verify exact wording")
    return " — ".join(labels)


def can_expand(speaker, query):
    return speaker in _index and not (speaker == "confucius" and next(_originals(query[:512]), None))


def _query_vector(query):
    if settings.EMBEDDING_PROVIDER == "siliconflow":
        return hosted.query(query[:512], MODEL, DIM)
    return encode([query[:512]])[0]


@lru_cache(maxsize=4)
def _lexicon(speaker):
    return library.Lexicon.from_snapshot(speaker, *_index[speaker])


def prefetch(speaker, query):
    """Reuse the question embedding on both the direct and expanded paths."""
    if speaker not in _index:
        return {}
    with measure("lookup"):
        return {"vector": _query_vector(subject_query(query)), "score_cache": {}}


_MISSING = object()


def direct_context(speaker, query, vector=None, *, score_cache=None):
    """Only publish a direct lookup after it passes the confidence gate."""
    if vector is None or ("《" in query and not work_name(query)):
        return ""
    with measure("lookup") as evidence:
        diagnostics = {}
        hits = _lexicon(speaker).retrieve(
            "", [], query=vector, question=subject_query(query), minimum=settings.ENGLISH_MIN_SCORE,
            probe=True, score_cache=score_cache,
            limit=5 - len(evidence.sources) if evidence else 5, diagnostics=diagnostics,
        )
        lead = diagnostics.get("lead_logit", diagnostics.get("best_logit"))
        if not hits or lead is None or lead < library.DIRECT_FLOOR:
            if evidence is not None:
                evidence.rerank.update(direct=False, preview=diagnostics)
            return ""
        if evidence is not None:
            evidence.rerank.update(diagnostics, direct=True)
        return _render(hits, evidence)


def with_requested_original(question: str, passage: str, body: str) -> str:
    """Only reproduce a short, curated primary text after its evidence check."""
    if "原文" not in question or re.search(r"不要|不必|不用|无需|不想|别.{0,5}原文", question):
        return body
    label, _, text = passage.partition("\n")
    # Never print the model's locator, OCR or an arbitrary retrieved paragraph.
    for row in _originals(subject_query(question)):
        if label == reference(row) and text == row["text"] and text.rstrip("。") not in body:
            return f"「{text}」{body}"
    return body


def _render(hits, evidence):
    passages = []
    for row, _ in hits:
        label = reference(row)
        if evidence is not None:
            evidence.add(row, label)
        passages.append(f"{label}\n" + " ".join(row["text"].split()))
    return "\n\n".join(passages)


def context(speaker: str, query: str, plan: str | None = None, *, vector=_MISSING, score_cache=None) -> str:
    with measure("lookup") as evidence:
        if plan is not None and can_expand(speaker, query):
            # Encode the original question once. Generated keywords stay local.
            if vector is _MISSING:
                vector = _query_vector(subject_query(query))
            slots = 5 - len(evidence.sources) if evidence is not None else 5
            hits = _lexicon(speaker).retrieve(
                plan, [], query=vector, minimum=settings.ENGLISH_MIN_SCORE, limit=slots, score_cache=score_cache,
                question=subject_query(query), diagnostics=evidence.rerank if evidence else None,
            )
        else:
            hits = search(speaker, query)
        return _render(hits, evidence)
