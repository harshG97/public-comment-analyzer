"""SQLite store: result cache, cost ledger and batch records.

The cache is keyed by a hash of the full request, so re-running any step with
the same prompt and input costs nothing. The ledger records every paid call
and is what the budget guard reads.
"""
from __future__ import annotations

import json
import sqlite3
import threading
import time
from pathlib import Path

_SCHEMA = """
CREATE TABLE IF NOT EXISTS cache (
    key TEXT PRIMARY KEY, model TEXT, purpose TEXT, data TEXT,
    input_tokens INTEGER, output_tokens INTEGER, cost_usd REAL, created_at REAL
);
CREATE TABLE IF NOT EXISTS ledger (
    id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, bucket TEXT, purpose TEXT, model TEXT, mode TEXT,
    input_tokens INTEGER, output_tokens INTEGER, cache_read_tokens INTEGER, cache_write_tokens INTEGER,
    cost_usd REAL, key TEXT
);
CREATE TABLE IF NOT EXISTS batches (
    batch_id TEXT PRIMARY KEY, purpose TEXT, bucket TEXT, created_at REAL, status TEXT
);
CREATE TABLE IF NOT EXISTS batch_items (
    batch_id TEXT, custom_id TEXT, key TEXT, PRIMARY KEY (batch_id, custom_id)
);
"""


class Store:
    def __init__(self, path: str | Path = ".cache/pca.db"):
        self.path = Path(path)
        if str(path) != ":memory:":
            self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._db = sqlite3.connect(str(path), check_same_thread=False)
        self._db.row_factory = sqlite3.Row
        with self._lock:
            self._db.executescript(_SCHEMA)
            self._db.commit()

    # ---- result cache ----
    def get_cached(self, key: str) -> dict | None:
        with self._lock:
            row = self._db.execute("SELECT * FROM cache WHERE key = ?", (key,)).fetchone()
        if row is None:
            return None
        return {"data": json.loads(row["data"]), "input_tokens": row["input_tokens"],
                "output_tokens": row["output_tokens"], "cost_usd": row["cost_usd"], "model": row["model"]}

    def put_cached(self, key: str, model: str, purpose: str, data: dict,
                   input_tokens: int, output_tokens: int, cost_usd: float) -> None:
        with self._lock:
            self._db.execute(
                "INSERT OR REPLACE INTO cache VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (key, model, purpose, json.dumps(data, ensure_ascii=False), input_tokens, output_tokens,
                 cost_usd, time.time()),
            )
            self._db.commit()

    # ---- cost ledger ----
    def record(self, *, bucket: str, purpose: str, model: str, mode: str, input_tokens: int,
               output_tokens: int, cache_read_tokens: int = 0, cache_write_tokens: int = 0,
               cost_usd: float, key: str = "") -> None:
        with self._lock:
            self._db.execute(
                "INSERT INTO ledger (ts, bucket, purpose, model, mode, input_tokens, output_tokens, "
                "cache_read_tokens, cache_write_tokens, cost_usd, key) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (time.time(), bucket, purpose, model, mode, input_tokens, output_tokens,
                 cache_read_tokens, cache_write_tokens, cost_usd, key),
            )
            self._db.commit()

    def spent(self, bucket: str | None = None) -> float:
        query, args = "SELECT COALESCE(SUM(cost_usd), 0) FROM ledger", ()
        if bucket is not None:
            query, args = query + " WHERE bucket = ?", (bucket,)
        with self._lock:
            return float(self._db.execute(query, args).fetchone()[0])

    def summary(self) -> list[dict]:
        """Spend grouped by bucket, purpose and model."""
        with self._lock:
            rows = self._db.execute(
                "SELECT bucket, purpose, model, mode, COUNT(*) AS calls, SUM(input_tokens) AS input_tokens, "
                "SUM(output_tokens) AS output_tokens, SUM(cost_usd) AS cost_usd FROM ledger "
                "GROUP BY bucket, purpose, model, mode ORDER BY bucket, purpose, model"
            ).fetchall()
        return [dict(row) for row in rows]

    # ---- batches ----
    def save_batch(self, batch_id: str, purpose: str, bucket: str, items: dict[str, str]) -> None:
        """Record a submitted batch. items maps custom_id to request key."""
        with self._lock:
            self._db.execute("INSERT OR REPLACE INTO batches VALUES (?, ?, ?, ?, ?)",
                             (batch_id, purpose, bucket, time.time(), "submitted"))
            self._db.executemany("INSERT OR REPLACE INTO batch_items VALUES (?, ?, ?)",
                                 [(batch_id, custom_id, key) for custom_id, key in items.items()])
            self._db.commit()

    def pending_batches(self) -> dict[str, dict[str, str]]:
        """batch_id -> {custom_id: key} for batches whose results were not collected yet."""
        with self._lock:
            ids = [r["batch_id"] for r in self._db.execute(
                "SELECT batch_id FROM batches WHERE status = 'submitted' ORDER BY created_at")]
            return {
                batch_id: {r["custom_id"]: r["key"] for r in self._db.execute(
                    "SELECT custom_id, key FROM batch_items WHERE batch_id = ?", (batch_id,))}
                for batch_id in ids
            }

    def finish_batch(self, batch_id: str, status: str = "collected") -> None:
        with self._lock:
            self._db.execute("UPDATE batches SET status = ? WHERE batch_id = ?", (status, batch_id))
            self._db.commit()

    def batch_bucket(self, batch_id: str) -> str:
        with self._lock:
            row = self._db.execute("SELECT bucket FROM batches WHERE batch_id = ?", (batch_id,)).fetchone()
        return row["bucket"] if row else ""
