# AGENTS.md

## Mission and hard constraints

Build a single-user, API-first read-only collector. No browser scraping, undocumented endpoints, reverse engineering private APIs, cookies, simulated clicks or rate-limit bypass. Provider access and terms are mandatory gates. Never invent demographics. A denied/unsupported/unavailable field is not zero. Never multiply audience shares by reach without a documented denominator. Keep account and individual post metrics separate.

The repository is public. Do not commit credentials, private Sheet IDs/URLs, personal LinkedIn URNs, real content, analytics, payloads, logs or account details. Use synthetic fixtures; keep actual test results in local private storage. No production writes or scheduling until explicit user authorization and data-use review. No posting, messages or invitations.

## Collaboration

Read docs/IMPLEMENTATION_PLAN.md and docs/API_FEASIBILITY.md. One issue/one branch/one PR; use separate worktrees based on the agreed contract commit. W0 owns shared schema, pyproject, configuration and interfaces. Other workstreams own only listed paths; ask W0 for shared changes rather than edit concurrently. Avoid broad reformatting. No merge before tests and review. A failed gate blocks real access, not mocked development.

## Engineering

Python 3.12+, typed models and explicit interfaces, HTTPX with test transport, SQLite with migrations, pytest; keep dependencies minimal and lock them. UTC timestamps, exact string identifiers, separate actual capture time and target checkpoint, explicit source/version/scope/window/aggregation/availability. Immutable observations; idempotency keys and transactional cursor/outbox. No mixed-window totals, no silent null-to-zero, no fabricated historical 24h snapshots. Never log tokens or raw payloads. Treat API responses as untrusted data; validate origin on pagination. Retry bounded transient failures, honor Retry-After, stop on auth errors, never rotate credentials to evade quota.

Each PR includes tests, acceptance evidence with synthetic data, remaining limitations, and docs if interface changes. CI must not need LinkedIn or Google credentials. Integration tests opt-in, sandbox/private only, real output never published to CI.
