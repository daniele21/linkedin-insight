# Implementation plan — v0.1
Date: 2026-12-15. Status: proposed architecture, feasibility not yet demonstrated.

## 1. Product scope and success criteria

Single-user, read-only ingestion from officially authorized LinkedIn APIs, automatic collection of own post inventory and available analytics, normalized historical observations, permitted reporting to a configured private Google Sheet. Start CLI-first; no web UI, LLM, MCP, multi-tenant SaaS, publishing, outreach or follower profiling in MVP. Demographic analytics are a separate hard gate; don't imply access merely because posts are available.

MVP acceptance: (1) consented documented endpoint returns own posts, (2) authorized performance request returns a verified metric for a known own post if available, (3) repeatable collection and restart do not duplicate observations, (4) unavailable fields remain null with status, (5) no real data or secrets leak, (6) permitted sink reconciles rows after retry, (7) stop on revoked authorization. Full strategic success additionally requires official per-post audience breakdown. If unavailable, decide explicitly whether a partial inventory/performance tool is worth continuing. See API_FEASIBILITY.md.

## 2. Architecture and data contracts

One process, single account, typed boundaries. Proposed modules:
```
src/linkedin_insight/
  config.py              # W0 configuration, validated no-secret defaults
  domain/                # W0 shared models, provider and sink contracts
  auth/                  # W1 authorization, credential store
  providers/
    dma/                 # W2 snapshot + changelog
    creator/             # W3 feature-gated official creator analytics
  storage/               # W4 SQLite migrations, repos, cursor, retention, outbox
  reporting/             # W5 Sheet schema/mapping, sync
  jobs/                  # W6 orchestrator, scheduling, retries, alerts
  cli.py                 # W0 shell, W6 commands via agreed interfaces
tests/
  fixtures/              # synthetic only, per-stream directories
  unit/
  contract/
  integration/           # opt-in, no real data in CI
docs/
  adr/
```

Data flow: authorized API -> provider adapter -> domain validation -> retention policy -> transactional DB -> reporting outbox -> private Google Sheet (only allowed fields). API availability and permission matrix is persisted as non-secret metadata. No other destinations by default.

Shared contracts to freeze before agent implementation:
- PostRef: provider, exact string member/post ID and URN where verified, canonical URL, published_at UTC nullable, content type nullable; aliases with provenance; no identity guessing. IDs never Excel floats.
- Observation: observation_id, post_ref or account scope (mutually exclusive), metric, numeric value or null, unit, source endpoint, API version, window_start/end nullable, aggregation lifetime/window/daily, target checkpoint optional, captured_at UTC actual, run_id, availability, provenance. Null states: UNSUPPORTED, NOT_GRANTED, NOT_REPORTED, TEMP_UNAVAILABLE, SUPPRESSED; explicit zero only if returned. Revisions append rather than overwrite old observations.
- DemographicObservation: post ref, capture timestamp, dimension, category, percentage or suppressed text, denominator nullable, source and status; full vs partial proxy calculated only on compatible dimensions. Manager+Director+CXO+Owner+VP+Partner as distinct seniority categories; founder/co-founder separate job-title dimension. Never count them together, never infer from connections, never estimate absolute audience without denominator.
- CollectionRun, Cursor, OutboxItem: state/error code, retries, API version, last success, idempotency key and timestamps. Do not retain response bodies by default.
- Provider capabilities (discover_posts, fetch_metrics, fetch_demographics, poll_changes) declare unsupported/permission denied explicitly. Provider returns typed observations; fake provider implements identical interface. Repository stores observations and cursor atomically. Sink upserts by explicit key and returns acknowledged keys.
- Configuration: separate DMA version (202312) from supported marketing version chosen at runtime; scopes only granted; source/sink allowlists; private target workbook config; default LIVE=false, SINK_WRITE=false, persistence denied until G2. No tokens/credentials in command history, URLs or logs.

Idempotency: unique key derived from provider/account/post/scope/metric/window/aggregation/checkpoint or intended run capture bucket; retry uses same observation/run key, deliberate later capture produces new key; compare actual capture time separately. For changelog use documented unique event ID and inclusive processedAt cursor. Never sum lifetime snapshots, overlapping export windows or distinct reach counts. Compute engagement rates only from consistent definitions and observations. Persist missing states without creating numeric values.

## 3. Work breakdown and ownership

Estimates are rough focused engineering effort after access (not approval or elapsed-time promises). Each stream works against fake providers and synthetic fixtures until explicit gates.

| Stream | Deliverable / paths | Dependencies | Acceptance | Effort |
|---|---|---|---|---|
| W0 Foundation & contracts | pyproject, config, domain, CLI skeleton, CI, ADR | none | install, lint/test, typed fake provider and sink interfaces, no credentials required | 0.5–1 d |
| W1 Access, auth & compliance | auth/, docs/adr/auth-and-data-use | W0 interfaces; owner consent for live | state/CSRF, exact redirect, expiry, secure token store, refresh only if granted, revoke/reauthorize, redacted logs; G1/G2 evidence | 1–2 d |
| W2 DMA discovery | providers/dma/, tests/unit/dma/ | W0, W1 token interface; live G1a | snapshot pagination, posts/reposts only, incremental changelog, delayed/empty response, dedup/cursor/restart tests; no unrelated profile data | 1–2 d |
| W3 Creator metrics & demographics | providers/creator/, tests/unit/creator/ | W0; W1 approval; W2 own URN for live | q=entity metrics and q=me isolated, supported aggregation combinations, status for denied/unsupported; no demographic implementation without G1c | 1–2 d mocked; live contingent |
| W4 Storage and lifecycle | storage/, tests/unit/storage/ | W0, retention policy from W1 before real persistence | migration, exact IDs, transactions, unique keys, idempotent retry, deletion/expiry, recovery | 1–2 d |
| W5 Reporting adapter | reporting/, tests/unit/reporting/ | W0 model, W4 outbox interface; G2 before real writes | dry-run, explicit mapping, preserve human cells/formulas, private Sheet test, verified upsert/duplicate handling | 1–2 d |
| W6 Orchestration and ops | jobs/, CLI job commands, deployment docs | W0; fake W2/W3/W4/W5; live all relevant gates | scheduler fake clock, 24/72h/7d/30d checkpoints, job lock, retry/alerts, token expiry, crash/resume | 1–2 d |
| W7 Integration & release | tests/integration/, docs/runbook.md | W1–W6; G1/G2 for real data | end-to-end synthetic and authorized canary, compare known post, reproducible CI, readiness report, rollback drill | 1–2 d |

W0 is critical first merge. W1 feasibility may begin immediately in parallel with W0. W2/W3/W4/W5/W6 may begin after W0 contract with test doubles; W6 integrates actual modules later. W7 starts its scenario/acceptance design with W0, integration only after interfaces land. W3 blocked for live use unless a valid eligible approval exists. W5 live export blocked by G2. If approval or demographic capability fails, stop those paths and report partial results.

## 4. Parallel execution plan

Wave A: owner runs portal steps and scope review (W1); agent A defines domain contracts and CI (W0); QA drafts acceptance scenarios (W7). No need to wait for approval to build contracts.
Wave B after W0 contract merge: agent B W2 DMA, agent C W3 mocked metrics capability matrix, agent D W4 storage, agent E W5 reporting fake sink, agent F W6 scheduler fake clock. W1 continues auth/terms. Each independent branch/worktree from contract baseline, one PR per stream, shared files owned by W0. If only three coding agents, group W2+W3, W4+W5, W1+W6 after W0. Do not have multiple agents edit pyproject/domain simultaneously.
Wave C: merge after contract tests, integrate W2/W3 -> W4 -> W5 via W6; run W7 synthetic E2E and controlled private API canary only for allowed capabilities.
Wave D: owner approves config/retention/private destination/schedule; deploy, monitor, document unsupported fields. No autonomous real-data collection before gates. Approval time unknown; no guaranteed dates.

Git branch names: feat/w0-foundation, feat/w1-auth, feat/w2-dma, feat/w3-creator, feat/w4-storage, feat/w5-reporting, feat/w6-jobs, test/w7-integration. Agent briefs and acceptance criteria in this table and issue bodies. Review order W0 first, then independent PRs, then orchestrator/integration; code owner reviews cross-cutting changes. Use PRs, no direct production deployment.

## 5. Detailed collection strategy

- Discovery: initial authorized snapshot restricted to MEMBER_SHARE_INFO; validate page shape, dedup, avoid collecting messages/contacts. If available, use changelog for incremental post changes with documented cadence/window. A gap beyond 28 days triggers snapshot reconciliation, not invented history. Record source event and processing time separately.
- Analytics: run per post with only approved metrics. Start one canary post, expand to recent own posts, then historical backfill within quotas. Prefer daily scheduling with targeted checkpoints at age 24h/72h/7d/30d when authorized and budget allows; scheduler records late/missed checkpoints truthfully. Historical metrics fetched now are not historical snapshots at exact age. Budget = eligible posts × supported metric requests × frequency + pagination; use actual quotas, prioritize recent posts, no speculative high-volume polling.
- Errors: 401/403 -> stop provider, notify/re-auth or mark denied; 429 -> honor Retry-After or bounded exponential backoff+jitter; 5xx/transport -> bounded retry; 400/schema/version -> fail clearly; no off-origin redirects with authorization. Prevent overlapping runs with lock; after crash replay unacknowledged outbox, not entire data set unnecessarily.
- Demographics: optional capability; if documented and granted, store category-level rows keyed by post/capture/dimension/category and preserve rounding/suppression. UI/export fallback not part of automated collector. Full and partial proxies distinct.
- Data lifecycle: delete/revoke/expire per actual terms and user control, including permitted downstream copies and backups. Minimize retention; no inference on individuals. No AI or third-party transfer unless applicable terms allow and owner authorizes. Logs contain counters/status only.

## 6. Existing remote reporting integration

Use a configurable existing private Content Lab Sheet; do not hardcode workbook identifiers or personal data in public repo. Private deployment reads live tab headers and schema. Intended targets: LI - Post unici (current view), LI - Storico rilevazioni (history), LI - Dettaglio recente (performance fields), LI - Demografia post (only verified data), LI - Periodi aggregati (account scope). Preserve editorial fields, formatting, formulas, other tabs and manually entered values. Review current schema before modifying; add dedicated API observation tab if schema cannot represent source/window/status without ambiguity. Use exact string keys and explicit mapping with version; batch reads/writes; use a least-privilege Google auth path to configured workbook; verify by readback. Dry-run diff first; staging copy with synthetic records; confirm permission and terms before real writes. After ambiguous network failure reconcile existing keys, no blind append. Document how to remove revoked data from the destination.

## 7. Quality and release gates

Unit: typed models; exact identifiers; null vs zero; wrong scopes; malformed payload; pagination loops/unsafe origins; quota/backoff; token expiration; idempotency; rollback/cursor; partial sink write; unsupported demographic; period mismatches; dates/timezone; suppressed percentages; full vs partial proxy. Synthetic fixtures only, never raw API responses.
Integration: fake API -> storage -> fake Sheet; replay, interruption and recovery; opt-in real read-only probe; controlled authorized canary -> private staging sink, readback; compare UI on same observation time/window, report deviations. CI lint/types/tests and secret scan. Deployment private service or local Docker/cron; no hardcoded provider version other than documented fixed DMA; no secrets in CI unless owner explicitly configures authorized private environment. Scheduler off by default. Runbook: pause, resume, revoke, delete, backup/restore within terms, inspect last-success, reauthorize, upgrade API version, rollback.
G0 foundation contract and no secrets; G1a inventory, G1b metrics, G1c demographics independently; G2 permitted storage/export; G3 synthetic E2E; G4 owner-approved canary and readback; G5 production enable only with owner approval. If G1c fails, report no-go for automated audience composition; if G1b fails, inventory-only proof does not satisfy full analytics.

## 8. Immediate actions / decisions

Owner: register app, accept terms and authenticate via developer portal locally; confirm actual scope names and token expiry without sharing token; if eligible, consult official support about creator analytics/demographics and reporting permission. Decide whether inventory-only/metrics-only is useful if demographics impossible. Consider making repository private before any real integration, although real data must stay outside git regardless.
Agent A: W0 contract PR (first). Agent B: W1 feasibility probe and compliance checklist (parallel). QA: W7 synthetic acceptance design. After contract merge dispatch W2–W6. No API results claimed today; implementation effort is contingent on findings. CLI-first is a proposal to minimize complexity; add UI/MCP only if justified after MVP.

Sources and exact probe steps: [API_FEASIBILITY.md](API_FEASIBILITY.md).
