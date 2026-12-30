"""Hybrid retrieval: dense vectors + BM25 keywords, fused, then re-ranked by a cross-encoder."""
import logging
import math
import re
import threading
from collections import Counter, defaultdict
from dataclasses import dataclass

from config import settings
from rag.embedder import DOCS, ERRORS, get_collections, get_model

log = logging.getLogger(__name__)

CANDIDATES = 20
MIN_SCORE = -4.0     # cross-encoder logit below which a chunk is treated as unrelated

STOPWORDS = set("a an and are as at be by can do does for from how i in is it me my of on or that the "
                "this to use was what when where which why will with you".split())


@dataclass
class Passage:
    title: str
    text: str
    url: str
    score: float


def _tokens(text: str) -> list[str]:
    words = re.findall(r"[a-z0-9_]+", text.lower())
    # Index snake_case names whole and in parts, so "daemon workers" finds "daemon_workers".
    words += [part for w in words if "_" in w for part in w.split("_") if part]
    return [w for w in words if w not in STOPWORDS]


class _BM25:
    def __init__(self, texts: list[str], k1: float = 1.5, b: float = 0.75):
        counts = [Counter(_tokens(t)) for t in texts]
        lengths = [sum(c.values()) for c in counts]
        average = sum(lengths) / max(len(lengths), 1) or 1
        self.postings: dict[str, list[tuple[int, float]]] = defaultdict(list)
        for i, count in enumerate(counts):
            norm = k1 * (1 - b + b * lengths[i] / average)
            for term, tf in count.items():
                self.postings[term].append((i, tf * (k1 + 1) / (tf + norm)))
        self.total = len(texts)

    def top(self, query: str, n: int) -> list[int]:
        scores: dict[int, float] = defaultdict(float)
        for term in set(_tokens(query)):
            hits = self.postings.get(term, [])
            idf = math.log(1 + (self.total - len(hits) + 0.5) / (len(hits) + 0.5))
            for i, weight in hits:
                scores[i] += idf * weight
        return sorted(scores, key=scores.get, reverse=True)[:n]


class _Index:
    def __init__(self, collection):
        data = collection.get(include=["documents", "metadatas"])
        self.collection = collection
        self.ids, self.texts, self.metas = data["ids"], data["documents"], data["metadatas"]
        self.position = {id_: i for i, id_ in enumerate(self.ids)}
        self.bm25 = _BM25([f"{m['title']} {t}" for m, t in zip(self.metas, self.texts)])


_lock = threading.RLock()
_indexes: dict[str, _Index] | None = None
_reranker = None


def _load() -> dict[str, _Index]:
    global _indexes, _reranker
    with _lock:
        if _indexes is None:
            indexes = {name: _Index(c) for name, c in get_collections().items()}
            get_model()
            try:
                from sentence_transformers import CrossEncoder
                _reranker = CrossEncoder(settings.RERANK_MODEL)
            except Exception as exc:    # offline first run: fused ranking still works
                log.warning("Re-ranker not available, using fused ranking only: %s", exc)
            _indexes = indexes
        return _indexes


def warm_up() -> None:
    _load()


def stats() -> dict:
    """Index state without triggering a load."""
    if _indexes is None:
        return {"ready": False, "passages": 0}
    return {"ready": True, "passages": sum(len(i.ids) for i in _indexes.values())}


def search(query: str, top_k: int = 5, collections: tuple[str, ...] = (DOCS,)) -> list[Passage]:
    """Return the best passages, or an empty list if nothing in the knowledge base is related."""
    indexes = _load()
    vector = get_model().encode([query], normalize_embeddings=True).tolist()
    candidates: list[tuple[float, _Index, int]] = []
    for name in collections:
        index = indexes[name]
        dense = index.collection.query(query_embeddings=vector, include=["distances"],
                                       n_results=min(CANDIDATES, len(index.ids)))
        fused: dict[int, float] = defaultdict(float)
        for rank, id_ in enumerate(dense["ids"][0]):
            fused[index.position[id_]] += 1 / (60 + rank)
        for rank, i in enumerate(index.bm25.top(query, CANDIDATES)):
            fused[i] += 1 / (60 + rank)
        candidates += [(score, index, i) for i, score in fused.items()]
    candidates.sort(key=lambda c: c[0], reverse=True)
    candidates = candidates[:CANDIDATES]
    if not candidates:
        return []

    if _reranker is not None:
        pairs = [(query, f"{ix.metas[i]['title']}\n{ix.texts[i]}") for _, ix, i in candidates]
        scores = [float(s) for s in _reranker.predict(pairs)]
        ranked = sorted(zip(scores, candidates), key=lambda x: x[0], reverse=True)
        ranked = [(s, c) for s, c in ranked if s >= MIN_SCORE]
    else:
        ranked = [(c[0], c) for c in candidates]
    return [Passage(ix.metas[i]["title"], ix.texts[i], ix.metas[i]["url"], round(score, 3))
            for score, (_, ix, i) in ranked[:top_k]]


def retrieve(query: str, top_k: int = 3) -> str:
    """Plain-text form of `search`."""
    return "\n".join(f"- {p.title}: {p.text}" for p in search(query, top_k))
