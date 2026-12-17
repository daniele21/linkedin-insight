# ADR 0002 — Read-only feasibility probe
Status: implemented; live verification remains an operator-local activity.

After obtaining a personal portability product grant and token in the official
developer portal, run in a private local terminal:
```sh
python -m linkedin_insight.auth.probe dma --scope r_dma_portability_self_serve --confirm-authorized
```
Use the exact granted scope shown by the portal (the shared API docs also name
r_dma_portability_member). The command prompts for the token without echoing it. Alternatively, create a
local `.env` file in the repo root with `LINKEDIN_ACCESS_TOKEN=...`, set
`chmod 600 .env`, verify `git check-ignore .env`, then run:
```sh
python -m linkedin_insight.auth.probe dma --scope r_dma_portability_self_serve --confirm-authorized --env-file .env
```
Only use a local .env file, never commit it; the repository already ignores
`.env` and `.env.*` except the safe `.env.example`. The loader does not
interpolate values or print the token. If `--env-file` is omitted, the existing
interactive prompt remains the default.
Do not place it in shell arguments, git, or chat. The default makes one official MEMBER_SHARE_INFO request, using version 202312.
It returns status and shape only; it does not persist data, follow pagination
or claim that the full post inventory has been verified. A delayed/empty response
is not proof of no posts.

## DMA diagnostics and schema inspection

Add `--check authorization` to verify the DMA authorization via the documented
memberAuthorizations finder. `--check doctor` first checks authorization and,
only if verified, probes PROFILE and MEMBER_SHARE_INFO. It stops on permission,
rate-limit or transient/transport failures. `--domain PROFILE` checks the
profile snapshot alone. A recognized 404 no-data message is distinguished from
other 404 responses; it does not prove that the member has no records.

To inspect one page of the own-post snapshot in memory:
```sh
python -m linkedin_insight.auth.probe dma --scope r_dma_portability_self_serve --confirm-authorized --env-file .env --check inspect
```
Add `--start 1` for the next page (start is the documented zero-based page index).
This performs one GET per explicit command; it never follows returned links.
The report contains counts of present/nonempty fields and JSON value types,
using a fixed allowlist of candidate labels, plus a count of unknown names
(the names themselves are not exposed). Link counts compare exact nonempty
candidate post-link strings only; shared destination URLs are excluded, and
conflicting candidates are counted separately. No URLs, IDs, field values,
raw paging links, or response bodies are printed or stored. Paging `total` and
next-link presence are hints, not proof of completeness. The official docs warn
that total may be inaccurate and prescribe a terminal no-data response for
pagination. This manual inspection does not certify G1a or identity.
Candidate metric/demographic field names, even if present, are not proof of
metric semantics, authorization or audience coverage. Keep the report private.


Only with approved Community Management access:
```sh
python -m linkedin_insight.auth.probe creator --scope r_member_postAnalytics --marketing-version YYYYMM --confirm-authorized
```
Replace YYYYMM with a currently supported marketing version. Prompt for a
verified own post URN and portal token. One lifetime impressions request;
a structurally valid response is not yet a comparison to native analytics.

No browser scraping, undocumented endpoints, retry loops, redirect following or
secret logging. No demographic probe because no official endpoint is confirmed.
Scope is operator-attested and actual authorization is determined by the API
response. This is not a full OAuth client, refresh manager, or production
scheduler; those remain in W1. Do not enable live persistence or sink writes.
No real probe is executed by the development or CI environment. Use the actual granted access only.

Official references: see docs/API_FEASIBILITY.md and Microsoft Learn's
Member Snapshot API and Member Post Statistics (REST.li entity union).
