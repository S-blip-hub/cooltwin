"""Keyword (BM25), semantic (embeddings) and hybrid retrieval over the passages."""
from __future__ import annotations
import re
from functools import lru_cache
from pathlib import Path
import numpy as np
from .corpus import Passage, load_passages

STOP = set("a an and are as at be by can do does for from has have how i if in is it its my of on or so that the their "
           "there this to was we what when where which who why will with would you your much many should could".split())


def _stem(w: str) -> str:
    for s in ("ations", "ation", "ings", "ing", "ies", "ed", "es", "s"):
        if w.endswith(s) and len(w) - len(s) >= 3:
            return w[: -len(s)]
    return w


def tokens(text: str) -> list[str]:
    return [_stem(w) for w in re.findall(r"[a-z0-9]+(?:\.[0-9]+)?", text.lower().replace("₂", "2")) if w not in STOP]


@lru_cache(maxsize=1)
def _embedder():
    """WordLlama: 256-dimensional static embeddings, small enough to run on a laptop CPU, no API key."""
    import wordllama
    from wordllama import WordLlama
    return WordLlama.load(cache_dir=Path(wordllama.__file__).parent, disable_download=True)


def embed(texts: list[str]) -> np.ndarray:
    v = np.asarray(_embedder().embed(texts), dtype=np.float32)
    return v / np.clip(np.linalg.norm(v, axis=1, keepdims=True), 1e-9, None)


class Retriever:
    def __init__(self, passages: list[Passage] | None = None, k1: float = 1.2, b: float = 0.4, rrf: int = 20):
        self.passages = passages or load_passages()
        self.k1, self.b, self.rrf = k1, b, rrf
        docs = [tokens(p.heading + " " + p.heading + " " + p.text) for p in self.passages]
        self.vocab = {t: i for i, t in enumerate(sorted({t for d in docs for t in d}))}
        tf = np.zeros((len(docs), len(self.vocab)))
        for i, d in enumerate(docs):
            for t in d:
                tf[i, self.vocab[t]] += 1
        L = tf.sum(1, keepdims=True); df = (tf > 0).sum(0)
        self.idf = np.log(1 + (len(docs) - df + 0.5) / (df + 0.5))
        self.W = self.idf * tf * (k1 + 1) / (tf + k1 * (1 - b + b * L / L.mean()))
        self.V = embed([p.heading + ". " + p.text for p in self.passages])

    def bm25(self, q: str) -> np.ndarray:
        idx = [self.vocab[t] for t in set(tokens(q)) if t in self.vocab]
        return self.W[:, idx].sum(1) if idx else np.zeros(len(self.passages))

    def dense(self, q: str) -> np.ndarray:
        return self.V @ embed([q])[0]

    def hybrid(self, q: str) -> np.ndarray:
        """Reciprocal rank fusion of the two rankings."""
        s = np.zeros(len(self.passages))
        for scores in (self.bm25(q), self.dense(q)):
            s[np.argsort(-scores)] += 1.0 / (self.rrf + 1 + np.arange(len(s)))
        return s

    def coverage(self, q: str) -> float:
        """Share of the question's information (IDF-weighted words) that its best passages contain."""
        qt = set(tokens(q))
        if not qt:
            return 0.0
        top = np.argsort(-self.hybrid(q))[:4]
        have = {t for i in top for t in tokens(self.passages[i].heading + " " + self.passages[i].text)}
        unseen = float(self.idf.max())
        w = {t: float(self.idf[self.vocab[t]]) if t in self.vocab else unseen for t in qt}
        return sum(v for t, v in w.items() if t in have) / sum(w.values())

    def confidence(self, q: str) -> float:
        """0.2 x word coverage + 0.8 x best semantic similarity. Low values mean the documents do not cover it."""
        return 0.2 * self.coverage(q) + 0.8 * float(self.dense(q).max())

    def search(self, q: str, k: int = 4, mode: str = "hybrid") -> list[tuple[Passage, float]]:
        s = getattr(self, mode)(q)
        return [(self.passages[i], float(s[i])) for i in np.argsort(-s)[:k]]
