"""Sentence embeddings, cached on disk, and k-means to group them.

Used only where a mistake costs little: to choose which comments a sampled docket reads (stratified sampling) and to
cut a very large docket into piles before points are listed. Never to decide that two comments or claims say the
same thing: embeddings place texts by subject, and opposite positions on one subject sit close together.

The model runs locally (sentence-transformers, all-MiniLM-L6-v2). It is downloaded on first use. Install with:

    pip install -e ".[embed]"

Vectors are cached in .cache/embeddings.db by model and text, so a docket is embedded once.
"""
from __future__ import annotations

import hashlib
import sqlite3
from pathlib import Path
from typing import Callable, Sequence

MODEL = "sentence-transformers/all-MiniLM-L6-v2"
DB = ".cache/embeddings.db"
BATCH = 256


def _key(model: str, text: str) -> str:
    return hashlib.sha256(f"{model}\n{text}".encode("utf-8")).hexdigest()


class Embedder:
    """encode: a function from texts to vectors, for tests. Without it the local model is loaded on first use."""

    def __init__(self, model: str = MODEL, db: str | Path = DB, encode: Callable[[list[str]], Sequence] | None = None):
        self.model = model
        self.db = Path(db)
        self._encode = encode
        self._loaded = None

    def _connect(self):
        self.db.parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(self.db)
        connection.execute("create table if not exists vectors (key text primary key, vector blob)")
        return connection

    def _model_encode(self, texts: list[str]):
        if self._encode is not None:
            return self._encode(texts)
        if self._loaded is None:
            try:
                from sentence_transformers import SentenceTransformer
            except ImportError as error:  # pragma: no cover - depends on the environment
                raise SystemExit('Embeddings need the optional packages: pip install -e ".[embed]"') from error
            self._loaded = SentenceTransformer(self.model)
        return self._loaded.encode(texts, batch_size=64, normalize_embeddings=True, show_progress_bar=len(texts) > 2000)

    def embed(self, texts: list[str]):
        """One unit-length row per text, in order."""
        import numpy as np

        keys = [_key(self.model, t) for t in texts]
        found: dict[str, object] = {}
        with self._connect() as connection:
            for start in range(0, len(keys), 900):
                chunk = keys[start:start + 900]
                rows = connection.execute(f"select key, vector from vectors where key in ({','.join('?' * len(chunk))})", chunk)
                found.update({k: np.frombuffer(v, dtype=np.float32) for k, v in rows})
            missing = [i for i, k in enumerate(keys) if k not in found]
            for start in range(0, len(missing), BATCH):
                part = missing[start:start + BATCH]
                vectors = np.asarray(self._model_encode([texts[i] for i in part]), dtype=np.float32)
                vectors /= np.maximum(np.linalg.norm(vectors, axis=1, keepdims=True), 1e-12)
                for i, vector in zip(part, vectors):
                    found[keys[i]] = vector
                connection.executemany("insert or replace into vectors values (?, ?)",
                                       [(keys[i], found[keys[i]].tobytes()) for i in part])
        return np.vstack([found[k] for k in keys]) if keys else np.zeros((0, 0), dtype=np.float32)


def kmeans(vectors, k: int, seed: str, iterations: int = 30) -> list[int]:
    """Group unit vectors into k groups by cosine similarity (k-means++ start, then Lloyd's). Same seed, same groups."""
    import numpy as np

    n = len(vectors)
    k = max(1, min(k, n))
    if k == 1:
        return [0] * n
    rng = np.random.default_rng(int(hashlib.sha256(seed.encode()).hexdigest()[:8], 16))
    centres = [vectors[rng.integers(n)]]
    for _ in range(1, k):  # k-means++: each new centre far from those chosen
        distance = 1 - np.max(vectors @ np.vstack(centres).T, axis=1)
        distance = np.clip(distance, 0, None)
        weights = distance / distance.sum() if distance.sum() > 0 else np.full(n, 1 / n)
        centres.append(vectors[rng.choice(n, p=weights)])
    centres = np.vstack(centres)
    labels = np.zeros(n, dtype=int)
    for _ in range(iterations):
        labels_new = np.argmax(vectors @ centres.T, axis=1)
        if _ and np.array_equal(labels_new, labels):
            break
        labels = labels_new
        for j in range(k):
            members = vectors[labels == j]
            if len(members):
                centre = members.mean(axis=0)
                centres[j] = centre / max(np.linalg.norm(centre), 1e-12)
    return [int(label) for label in labels]
