# ADR 0002 — Read-only feasibility probe
Status: implemented, synthetic tests supplied; live verification pending.

After obtaining a personal portability product grant and token in the official
developer portal, run in a private local terminal:
```sh
python -m linkedin_insight.auth.probe dma --scope r_dma_portability_self_serve --confirm-authorized
```
Use the exact granted scope shown by the portal (the shared API docs also name
r_dma_portability_member). The command prompts for the token without echoing it.
Do not place it in shell arguments, git, or chat. It makes one official
MEMBER_SHARE_INFO request, using version 202312. It returns status and shape
only; it does not persist data, follow pagination or claim that the full post
inventory has been verified. A delayed/empty response is not proof of no posts.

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
No real probe was run by this PR author. Use the actual granted access only.

Official references: see docs/API_FEASIBILITY.md and Microsoft Learn's
Member Snapshot API and Member Post Statistics (REST.li entity union).
