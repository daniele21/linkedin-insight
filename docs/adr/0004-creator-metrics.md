# ADR 0004 — Creator metric adapter
Status: mocked implementation; no Community Management approval or live results.

The adapter builds the documented memberCreatorPostAnalytics q=entity and q=me
requests. Lifetime totals only in this iteration; daily and windowed metrics
return explicit UNSUPPORTED until their metric-specific date semantics are
implemented. Handles both documented metricType formats and verifies returned
post/metric/time scope. Empty response is NOT_REPORTED, not zero. Stop remaining
requests after authorization failure, rate limiting or transient errors.

Only HTTPX MockTransport and synthetic identifiers/token are accepted.
Production token source, bounded retries, permission/retention policy and
controlled live canary must land before allowing a real transport.
Demographics remain unsupported: no guessed endpoints.
Official source: https://learn.microsoft.com/en-us/linkedin/marketing/community-management/members/post-statistics
