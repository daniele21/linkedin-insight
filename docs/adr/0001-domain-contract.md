# ADR 0001 — Offline domain contract
Status: proposed in W0; merge required before independent implementation.

Use strict immutable Pydantic models, UTC-aware timestamps and exact string identifiers.
Observation identity includes run ID, source, post/account, metric, aggregation and window.
An intentional later capture receives a new run ID. A retry reuses it. Future repository
must atomically commit observations, cursor and pending reporting outbox. Missing values
are explicit enum states, not zeros. Provider/sink contracts support synthetic tests.
No live switches are usable until W1/G1/G2 implement authorized configuration.
CLI demo is synthetic only. No raw payload storage. A complete transitive dependency lock,
static lint/type checks and production credential support remain release tasks.

Run locally (Python 3.12+):
```sh
python -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
python -m pytest
linkedin-insight doctor
linkedin-insight demo
```
