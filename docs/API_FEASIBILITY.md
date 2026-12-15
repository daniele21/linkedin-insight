# API feasibility — gate G1

Status: documentation reviewed 2026-12-15; live credentials and API responses NOT tested.

## Access routes

| Capability | Personal DMA | Community Management |
|---|---|---|
| Post discovery | MEMBER_SHARE_INFO snapshot; verify URNs and dates | Verify approved read scope and Posts finder |
| Incremental discovery | Member changelog, after consent, 28-day lookback | Verify supported mechanism |
| Post metrics | No documented analytics domain | memberCreatorPostAnalytics, scope r_member_postAnalytics |
| Video metrics | Not documented | Verify memberCreatorVideoAnalytics access/version |
| Per-post demographics | Not documented | Not documented in member post statistics |
| Auth | Member self-service, EEA/Switzerland eligibility | Approved registered legal organization, commercial use case |

No undocumented endpoints, cookies, browser automation, scraping or substitution of organization/ad demographics for personal post demographics.

## A. Human onboarding (blocking live tests)

1. Open https://developer.linkedin.com/apps; create an app using the dedicated Member Data Portability (Member) default Company Page referenced in the official onboarding instructions. Do not invent a company or commercial use case. Choose an app display name that satisfies platform branding rules.
2. In Products, request Member Data Portability API (Member), review terms, consent if eligible.
3. In OAuth token tools select the granted scope shown by the portal. Onboarding docs specify `r_dma_portability_self_serve`; shared endpoint docs list `r_dma_portability_member` (and third-party scope). Resolve this documentation inconsistency with the actual grant/official support; never assume the scopes are interchangeable.
4. Save token only in OS keyring or local untracked secret store. Record scope names, expiry, consent status without token values. No real payloads in public repository.
5. For Community Management, only explore if actual eligibility is met; review requirements and terms. Ask LinkedIn developer support specifically whether authorized self-analytics includes demographics by seniority, job title, industry, company size, company, location, and whether permitted aggregate reporting to a private Sheet is allowed. No application misrepresentation.

## B. Minimal probe (GET only; no permanent storage)

- Snapshot: `GET https://api.linkedin.com/rest/memberSnapshotData?q=criteria&domain=MEMBER_SHARE_INFO`. Use `Linkedin-Version: 202312`, the only documented version for this endpoint. Bearer token from environment/secure store; no token logging. Allow pagination following documented semantics, never follow off-origin URLs. Test empty/not-ready responses and delayed availability; do not treat as proof no posts exist.
- Changelog: `GET https://api.linkedin.com/rest/memberChangeLogs?q=memberAndApplication&count=10`, version 202312. Verify post events only; avoid persisting unrelated activity. Inclusive processedAt checkpoint; dedup by documented event ID, only advance after durable commit. Observe 28-day window and recommended cadence; alert on gaps.
- Only if approved: `GET https://api.linkedin.com/rest/memberCreatorPostAnalytics` with q=entity, entity=known own share/ugcPost URN, queryType=IMPRESSION, aggregation=TOTAL. Use a currently supported marketing version (explicit config, verify sunset), REST.li headers and correct encoded URN. Then test each supported metric separately. Test q=me independently; aggregate data never assigned to a post. Test DAILY only for supported metric combinations. No probing private or guessed demographic endpoints.
- Compare a recent known own post with native analytics, same observation time and same lifetime/date-range semantics; document latency and count differences rather than silently reconcile.
- Check if provider exposes permitted per-post demographic dimensions using published docs or written support guidance. Confirm audience denominator, suppression/rounding, scope and retention. If no endpoint is documented or permission denied, mark unsupported; no scraping fallback.

## C. Evidence report (redacted)

For each source/capability record official URL, API version, requested and granted scopes, request shape (without token or real URNs), HTTP status, returned field names/types, freshness, range/aggregation semantics, quota headers if available, support/terms evidence, result VERIFIED / DOCUMENTED_NOT_TESTED / NOT_GRANTED / NOT_DOCUMENTED / TEMPORARILY_UNAVAILABLE. Never include identifiable records or values from a real response in public issues or commits. Synthetic fixtures only.

## Gates

- G1a discovery: authorized post list returned, stable identity and pagination verified. If unavailable, keep only fake provider and stop live work.
- G1b performance: authorized at least impressions/reach returned for same own post; corroborate scope/version. If unavailable, do not claim automated analytics.
- G1c demographics: official permission and actual response containing per-post breakdown. Without both, no automated demographic feature; no inferred proxy or workaround.
- G2 data-use: review applicable terms for collection, retention, private Sheet export, revocation/deletion, and any AI access; set explicit per-field retention and sink allowlist. Deny by default until recorded. Seek professional legal advice if ambiguous. Do not assume portability or possession of token authorizes unlimited storage/export.
- Refresh tokens: verify actual product grant and response. Programmatic refresh is not universally available; on expiry or revocation stop and request reauthorization. No bypass.

## Official sources

- [Personal portability onboarding](https://learn.microsoft.com/en-us/linkedin/dma/member-data-portability/member-data-portability-member/)
- [Snapshot domains](https://learn.microsoft.com/en-us/linkedin/dma/member-data-portability/shared/snapshot-domain)
- [Snapshot API](https://learn.microsoft.com/en-us/linkedin/dma/member-data-portability/shared/member-snapshot-api)
- [Changelog API](https://learn.microsoft.com/en-us/linkedin/dma/member-data-portability/shared/member-changelog-api)
- [Member post statistics](https://learn.microsoft.com/en-us/linkedin/marketing/community-management/members/post-statistics)
- [Community Management review](https://learn.microsoft.com/en-us/linkedin/marketing/community-management-app-review)
- [OAuth](https://learn.microsoft.com/en-us/linkedin/shared/authentication/authorization-code-flow)
- [Refresh tokens](https://learn.microsoft.com/en-us/linkedin/shared/authentication/programmatic-refresh-tokens)
- [DMA terms](https://www.linkedin.com/legal/l/portability-api-terms)
- [Restricted uses](https://learn.microsoft.com/en-us/linkedin/marketing/restricted-use-cases)
- [Data storage requirements](https://learn.microsoft.com/en-us/linkedin/marketing/data-storage-requirements)
