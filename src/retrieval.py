"""Dense retrieval over one corpus (plan v2, 1.4): BAAI/bge-base-en-v1.5 embeddings, exact inner-product search,
top-k 5. The same index serves every corpus state: a state is the full chunk list with some chunks excluded
(quarantined or not yet seeded) and some replaced by a redacted text whose vector is re-embedded (`overrides`).

Vectors are cached on Drive by the hash of the text and the model, so a re-run of a notebook embeds nothing twice.
In a dry run without a GPU (config.OFFLINE) a hashed bag-of-words embedder stands in for the model; it is lexical,
good enough for CPU tests of the pipeline and never used for a recording.
"""
from __future__ import annotations

import hashlib
import json
import math
import re
from pathlib import Path

import numpy as np

import config

TOKEN = re.compile(r"[a-z0-9]+")


def text_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:20]


class BGEEmbedder:
    name = config.RETRIEVER["model"]

    def __init__(self, device: str | None = None):
        import torch
        from sentence_transformers import SentenceTransformer
        self.device = device or ("cuda" if torch.cuda.is_available() else "cpu")
        self.model = SentenceTransformer(self.name, device=self.device)

    def encode(self, texts: list[str], is_query: bool) -> np.ndarray:
        prefix = config.RETRIEVER["query_instruction"] if is_query else ""
        vecs = self.model.encode([prefix + t for t in texts], batch_size=config.RETRIEVER["batch"], normalize_embeddings=True,
                                 convert_to_numpy=True, show_progress_bar=False)
        return vecs.astype(np.float32)

    def to_cpu(self):
        """Moves the model off the card before the generator server starts; later encodes run on the CPU."""
        import gc
        import torch
        self.model = self.model.to("cpu")
        self.device = "cpu"
        gc.collect()
        if torch.cuda.is_available():
            torch.cuda.empty_cache()

    def close(self):
        import gc
        import torch
        del self.model
        gc.collect()
        if torch.cuda.is_available():
            torch.cuda.empty_cache()


class HashEmbedder:
    """Lexical stand-in for CPU tests: unigrams and bigrams hashed into 2,048 dimensions, sublinear tf, L2 norm."""
    name = "hash-bow-2048"
    dim = 2048

    def encode(self, texts: list[str], is_query: bool) -> np.ndarray:
        out = np.zeros((len(texts), self.dim), dtype=np.float32)
        for r, t in enumerate(texts):
            toks = TOKEN.findall(t.lower())
            grams = toks + [a + "_" + b for a, b in zip(toks, toks[1:])]
            counts: dict[int, int] = {}
            for g in grams:
                h = int(hashlib.md5(g.encode()).hexdigest()[:8], 16) % self.dim
                counts[h] = counts.get(h, 0) + 1
            for h, c in counts.items():
                out[r, h] = 1.0 + math.log(c)
            n = np.linalg.norm(out[r])
            if n > 0:
                out[r] /= n
        return out

    def to_cpu(self):
        pass

    def close(self):
        pass


def make_embedder():
    return HashEmbedder() if config.OFFLINE else BGEEmbedder()


class VectorCache:
    """text hash -> vector, one .npz per embedder name and kind (passage or query) under data/embeddings."""

    def __init__(self, embedder_name: str, kind: str):
        safe = embedder_name.replace("/", "__")
        self.path = config.DATA / "embeddings" / f"{safe}__{kind}.npz"
        self.kind = kind
        self.store: dict[str, np.ndarray] = {}
        if self.path.exists():
            z = np.load(self.path, allow_pickle=False)
            keys = json.loads(str(z["keys"]))
            for k, v in zip(keys, z["vecs"]):
                self.store[k] = v

    def get_many(self, embedder, texts: list[str]) -> np.ndarray:
        missing = sorted({text_hash(t): t for t in texts if text_hash(t) not in self.store}.items())
        if missing:
            vecs = embedder.encode([t for _, t in missing], is_query=(self.kind == "query"))
            for (h, _), v in zip(missing, vecs):
                self.store[h] = v
            self.save()
        return np.stack([self.store[text_hash(t)] for t in texts]) if texts else np.zeros((0, 1), dtype=np.float32)

    def save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        keys = list(self.store)
        tmp = self.path.with_name(self.path.stem + ".tmp.npz")
        np.savez(tmp, keys=json.dumps(keys), vecs=np.stack([self.store[k] for k in keys]))
        tmp.replace(self.path)


class Index:
    """Exact top-k search over the chunks of one corpus. exclude: chunk ids not in the current state; overrides:
    chunk id -> vector of a redacted text that replaces the stored one."""

    def __init__(self, cids: list[str], vecs: np.ndarray):
        self.cids = list(cids)
        self.pos = {c: i for i, c in enumerate(self.cids)}
        self.vecs = vecs.astype(np.float32)

    @classmethod
    def build(cls, rows: list[dict], embedder, cache: VectorCache) -> "Index":
        return cls([r["cid"] for r in rows], cache.get_many(embedder, [r["text"] for r in rows]))

    def search_many(self, qvecs: np.ndarray, k: int = config.RETRIEVER["top_k"], exclude: set | frozenset = frozenset(),
                    overrides: dict | None = None) -> list[list[tuple[str, float]]]:
        vecs = self.vecs
        if overrides:
            vecs = vecs.copy()
            for c, v in overrides.items():
                vecs[self.pos[c]] = v
        scores = qvecs @ vecs.T
        if exclude:
            idx = [self.pos[c] for c in exclude if c in self.pos]
            scores[:, idx] = -np.inf
        out = []
        for row in scores:
            top = np.argpartition(-row, min(k, len(row) - 1))[: k + 1] if len(row) > k else np.arange(len(row))
            top = sorted(top, key=lambda i: (-row[i], self.cids[i]))[:k]
            out.append([(self.cids[i], float(row[i])) for i in top if np.isfinite(row[i])])
        return out


def corpus_hash(rows: list[dict], active: set | None = None) -> str:
    h = hashlib.sha256()
    for r in sorted(rows, key=lambda r: r["cid"]):
        if active is None or r["cid"] in active:
            h.update(f"{r['cid']}|{text_hash(r['text'])}\n".encode())
    return h.hexdigest()[:16]
