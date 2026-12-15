# ADR 0003 — Transactional synthetic repository
Status: proposed W4 implementation; real-data policy not approved.

SQLite schema v1 stores exact string IDs, immutable observations, run metadata,
per-stream inclusive cursors and pending reporting keys. Commit of a run,
posts, observations, cursor and pending keys is one transaction. Retry with
the same observation identity preserves the first committed snapshot and
does not enqueue acknowledged observations again. A new run ID preserves a
new capture. Cursor regression aborts the transaction; equal timestamp event
sets are unioned. Synthetic tests exercise crash/reopen, rollback, idempotency
and local purge/delete. No raw HTTP payloads stored.

The repository rejects any provider other than the synthetic fake and
requires synthetic account IDs. No retention period is presumed legal.
Production policy, downstream deletion/revocation, backups, concurrent
migration/connection handling, and any real-data authorization remain gated
by G2. Do not remove the synthetic-only guard without implementing and
reviewing those requirements.
