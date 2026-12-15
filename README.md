# Insight Collector

Personal, single-user, API-first analytics collector for one's own LinkedIn member content. Independent project, not affiliated with LinkedIn or Microsoft.

**Status (2026-12-15): planning / feasibility.** No production API access or demographic coverage has been demonstrated. The repository is public; do not commit real member data, identifiers, private reporting URLs, tokens, credentials or production payloads.

## Goals

- Discover authorized member posts and collect supported analytics automatically.
- Preserve time-stamped, comparable observations (24h, 72h, 7d, 30d and historical windows where available).
- Track distribution, engagement, conversion and, only if an official authorized interface exposes it, per-post audience composition.
- Deliver permitted metrics to a configurable private Google Sheets workbook.
- Use only documented, authorized APIs and truthful app-access requests. No scraping, DOM extraction, private endpoints, session cookies or browser automation.

## Start here

- [Implementation plan and parallel workstreams](docs/IMPLEMENTATION_PLAN.md)
- [Agent development rules](AGENTS.md)
- [API feasibility checklist](docs/API_FEASIBILITY.md)

## Architecture proposal

Python 3.12+, HTTPX, Pydantic, SQLite with migrations, pytest, CLI first, Docker optional. OAuth authorization-code flow and secure local credential storage. Background execution via an explicitly configured scheduler, only after access and retention/export terms are verified. No LLM required for collection.

API access is a gated capability, not a feature promised by this repository. Where demographics are unavailable, record an explicit unsupported/missing status; do not infer them from account-level data.

## Security

Public code and synthetic test fixtures only. Configure real secrets, post identifiers, sheet IDs and private data locally or in an authorized deployment secret store. Never share them in issues, logs, git, or CI artifacts. Review provider terms before persistence, export, automated jobs or third-party access.

See the plan for go/no-go gates and workstream dependencies.
