"""SQLite implementation of the repository contract (synthetic mode only)."""
from __future__ import annotations

from collections.abc import Sequence
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
import sqlite3

from ..domain.models import (
    CollectionRun, Cursor, DemographicObservation, Observation, OutboxItem,
    PostRef,
)

SCHEMA_VERSION = 1
SCHEMA = """
CREATE TABLE runs (
  run_id TEXT PRIMARY KEY, provider TEXT NOT NULL, payload TEXT NOT NULL
);
CREATE TABLE posts (
  provider TEXT NOT NULL, account_id TEXT NOT NULL, post_id TEXT NOT NULL,
  payload TEXT NOT NULL, PRIMARY KEY (provider, account_id, post_id)
);
CREATE TABLE observations (
  key TEXT PRIMARY KEY, provider TEXT NOT NULL, account_id TEXT NOT NULL,
  post_id TEXT, run_id TEXT NOT NULL REFERENCES runs(run_id),
  captured_at TEXT NOT NULL,
  kind TEXT NOT NULL CHECK (kind IN ('metric','demographic')),
  payload TEXT NOT NULL,
  FOREIGN KEY (provider, account_id, post_id)
    REFERENCES posts(provider, account_id, post_id)
);
CREATE INDEX observations_account_time ON observations(provider,account_id,captured_at);
CREATE TABLE cursors (
  provider TEXT NOT NULL, account_id TEXT NOT NULL, stream TEXT NOT NULL,
  payload TEXT NOT NULL, PRIMARY KEY(provider,account_id,stream)
);
CREATE TABLE outbox (
  key TEXT PRIMARY KEY REFERENCES observations(key) ON DELETE CASCADE
);
"""


class SQLiteRepository:
    """Single-process connection; explicit transactions and synthetic-only guard.

    Real provider data is refused; G2 must define actual policy before changing
    this guard. This module does not claim that generic storage is authorized.
    """
    def __init__(self, path: str | Path = ":memory:"):
        self._conn = sqlite3.connect(str(path), isolation_level=None, timeout=5.0)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA foreign_keys=ON")
        try:
            self._migrate()
        except BaseException:
            self._conn.close()
            raise

    def __enter__(self) -> SQLiteRepository:
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.close()

    def close(self) -> None:
        self._conn.close()

    @contextmanager
    def _transaction(self):
        self._conn.execute("BEGIN IMMEDIATE")
        try:
            yield
        except BaseException:
            self._conn.rollback()
            raise
        else:
            self._conn.commit()

    def _migrate(self) -> None:
        version = self._conn.execute("PRAGMA user_version").fetchone()[0]
        if version == SCHEMA_VERSION:
            return
        if version != 0:
            raise RuntimeError("Unsupported database schema version")
        # executescript may implicitly commit; put the transaction in the script.
        try:
            self._conn.executescript(f"BEGIN IMMEDIATE;\n{SCHEMA}\nPRAGMA user_version=1;\nCOMMIT;")
        except BaseException:
            self._conn.rollback()
            raise

    @staticmethod
    def _require_synthetic(provider: str, account_id: str | None = None) -> None:
        if provider != "fake" or (account_id is not None and not account_id.startswith("synthetic-")):
            raise PermissionError("Only synthetic provider fixtures may be persisted before G2")

    def commit_batch(
        self, run: CollectionRun, posts: Sequence[PostRef],
        observations: Sequence[Observation | DemographicObservation],
        cursor: Cursor | None = None,
    ) -> None:
        self._require_synthetic(run.provider)
        for post in posts:
            self._require_synthetic(post.provider, post.account_id)
            if post.provider != run.provider:
                raise ValueError("post belongs to a different provider")
        for obs in observations:
            account = obs.account_id if isinstance(obs, Observation) else obs.post.account_id
            self._require_synthetic(obs.source.provider, account)
            if obs.capture.run_id != run.run_id or obs.source.provider != run.provider:
                raise ValueError("observation run/provider mismatch")
            if obs.post is not None:
                self._require_synthetic(obs.post.provider, obs.post.account_id)
        if cursor:
            self._require_synthetic(cursor.provider, cursor.account_id)
            if cursor.provider != run.provider:
                raise ValueError("cursor provider mismatch")

        with self._transaction():
            previous = self._conn.execute("SELECT payload FROM runs WHERE run_id=?", (run.run_id,)).fetchone()
            if previous:
                prior_run = CollectionRun.model_validate_json(previous["payload"])
                if prior_run.provider != run.provider or prior_run.started_at != run.started_at:
                    raise ValueError("run identity reused with incompatible metadata")
            self._conn.execute(
                "INSERT INTO runs VALUES (?,?,?) ON CONFLICT(run_id) DO UPDATE SET payload=excluded.payload",
                (run.run_id, run.provider, run.model_dump_json()))
            for post in posts:
                self._conn.execute(
                    "INSERT INTO posts VALUES (?,?,?,?) ON CONFLICT(provider,account_id,post_id) "
                    "DO UPDATE SET payload=excluded.payload",
                    (post.provider, post.account_id, post.post_id, post.model_dump_json()))
            for obs in observations:
                post_id = obs.post.post_id if obs.post else None
                account = obs.account_id if isinstance(obs, Observation) else obs.post.account_id
                key = obs.observation_id
                kind = "metric" if isinstance(obs, Observation) else "demographic"
                inserted = self._conn.execute(
                    "INSERT INTO observations VALUES (?,?,?,?,?,?,?,?) ON CONFLICT(key) DO NOTHING",
                    (key, obs.source.provider, account, post_id, run.run_id,
                     obs.capture.captured_at.isoformat(timespec="microseconds"), kind, obs.model_dump_json()))
                if inserted.rowcount == 1:
                    self._conn.execute("INSERT INTO outbox VALUES (?)", (key,))
            if cursor is not None:
                existing = self.get_cursor(cursor.provider, cursor.account_id, cursor.stream)
                if existing and cursor.processed_at < existing.processed_at:
                    raise ValueError("cursor cannot regress")
                if existing and cursor.processed_at == existing.processed_at:
                    merged_ids = tuple(sorted(set(existing.event_ids) | set(cursor.event_ids)))
                    cursor = cursor.model_copy(update={"event_ids": merged_ids})
                self._conn.execute(
                    "INSERT INTO cursors VALUES (?,?,?,?) ON CONFLICT(provider,account_id,stream) "
                    "DO UPDATE SET payload=excluded.payload",
                    (cursor.provider, cursor.account_id, cursor.stream, cursor.model_dump_json()))

    def get_cursor(self, provider: str, account_id: str, stream: str) -> Cursor | None:
        self._require_synthetic(provider, account_id)
        row = self._conn.execute(
            "SELECT payload FROM cursors WHERE provider=? AND account_id=? AND stream=?",
            (provider, account_id, stream)).fetchone()
        return Cursor.model_validate_json(row["payload"]) if row else None

    @staticmethod
    def _decode(row: sqlite3.Row) -> Observation | DemographicObservation:
        cls = Observation if row["kind"] == "metric" else DemographicObservation
        return cls.model_validate_json(row["payload"])

    def pending(self, limit: int = 100) -> Sequence[OutboxItem]:
        if not 1 <= limit <= 1000:
            raise ValueError("limit must be 1..1000")
        rows = self._conn.execute(
            "SELECT o.key,o.kind,o.payload FROM outbox b JOIN observations o ON o.key=b.key "
            "ORDER BY b.rowid LIMIT ?", (limit,)).fetchall()
        return tuple(OutboxItem(key=row["key"], observation=self._decode(row)) for row in rows)

    def acknowledge(self, keys: Sequence[str]) -> None:
        with self._transaction():
            for key in set(keys):
                if not self._conn.execute("SELECT 1 FROM observations WHERE key=?", (key,)).fetchone():
                    raise ValueError("unknown observation key")
                self._conn.execute("DELETE FROM outbox WHERE key=?", (key,))

    def count_observations(self) -> int:
        return self._conn.execute("SELECT COUNT(*) FROM observations").fetchone()[0]

    def _remove_orphan_runs(self) -> None:
        self._conn.execute("DELETE FROM runs WHERE NOT EXISTS "
                           "(SELECT 1 FROM observations WHERE observations.run_id=runs.run_id)")

    def purge_before(self, cutoff: datetime) -> int:
        """Synthetic retention exercise only; no default legal retention duration."""
        if cutoff.tzinfo is None or cutoff.utcoffset() is None:
            raise ValueError("timezone-aware cutoff required")
        bound = cutoff.astimezone(timezone.utc).isoformat(timespec="microseconds")
        with self._transaction():
            deleted = self._conn.execute("DELETE FROM observations WHERE captured_at < ?", (bound,)).rowcount
            self._remove_orphan_runs()
            return deleted

    def delete_account(self, provider: str, account_id: str) -> int:
        """Synthetic revocation exercise, including local pending outbox."""
        self._require_synthetic(provider, account_id)
        with self._transaction():
            args = (provider, account_id)
            deleted = self._conn.execute("DELETE FROM observations WHERE provider=? AND account_id=?", args).rowcount
            self._conn.execute("DELETE FROM posts WHERE provider=? AND account_id=?", args)
            self._conn.execute("DELETE FROM cursors WHERE provider=? AND account_id=?", args)
            self._remove_orphan_runs()
            return deleted
