"""Read-only feasibility diagnostic; not a production collector.

The operator obtains a token through the official developer portal. No raw
response, access token, post URN, or member record is printed or stored.
"""
from __future__ import annotations

import argparse
from getpass import getpass
from pathlib import Path
import json
from hashlib import sha256
import re
import sys
from typing import Literal
from urllib.parse import quote

import httpx
from dotenv import dotenv_values

API_ORIGIN = "https://api.linkedin.com"
DMA_SCOPES = frozenset({"r_dma_portability_self_serve", "r_dma_portability_member"})
CREATOR_SCOPE = "r_member_postAnalytics"
POST_URN = re.compile(r"urn:li:(share|ugcPost):[0-9]+")
VERSION = re.compile(r"20[0-9]{2}(0[1-9]|1[0-2])")
MAX_BODY_BYTES = 2 * 1024 * 1024
MAX_INVENTORY_REQUESTS = 20
DEFAULT_INVENTORY_REQUESTS = 8

# Output keys are fixed candidates, not arbitrary provider-controlled strings.
# Their presence does not establish a documented analytics capability.
_SHARE_FIELDS = frozenset({
    "Date", "ShareDate", "ShareLink", "ShareCommentary", "SharedUrl", "SharedURL",
    "MediaUrl", "MediaURL", "Visibility", "Text", "URL", "Url", "PostUrl",
    "PostURL", "PostId", "PostURN", "PostUrn", "URN", "Id", "Commentary",
    "date", "createdAt", "publishedAt", "shareLink", "shareCommentary",
    "sharedUrl", "mediaUrl", "visibility", "text", "url", "postUrl",
    "postId", "postUrn", "urn", "id", "commentary",
    "Impressions", "impressions", "Reach", "reach", "Reactions", "reactions",
    "Likes", "likes", "Comments", "comments", "Shares", "shares",
    "Reposts", "reposts", "Clicks", "clicks", "Demographics", "demographics",
})
_LINK_FIELDS = ("ShareLink", "shareLink", "PostUrl", "PostURL", "postUrl")


def _post_link_candidates(records: list[dict]) -> tuple[list[str], int]:
    links = []
    conflicting = 0
    for row in records:
        candidates = {row[k] for k in _LINK_FIELDS
                      if isinstance(row.get(k), str) and row[k].strip()}
        if len(candidates) == 1:
            links.append(next(iter(candidates)))
        elif len(candidates) > 1:
            conflicting += 1
    return links, conflicting


def _schema_summary(records: list[dict], paging: object) -> dict[str, object]:
    """Summarize known field coverage and exact link equality, never values."""
    fields = {}
    unknown = set()
    for row in records:
        unknown.update(row.keys() - _SHARE_FIELDS)
    for name in sorted(_SHARE_FIELDS):
        values = [row[name] for row in records if name in row]
        if values:
            fields[name] = {
                "present": len(values),
                "nonempty": sum(v is not None and v != "" and v != [] and v != {}
                                for v in values),
                "types": sorted({type(v).__name__ for v in values}),
            }
    links, conflicting = _post_link_candidates(records)
    page_info: dict[str, object] = {"metadata_present": isinstance(paging, dict)}
    if isinstance(paging, dict):
        for key in ("start", "count", "total"):
            value = paging.get(key)
            if type(value) is int and value >= 0:
                page_info[key] = value
        relations = paging.get("links")
        if isinstance(relations, list):
            page_info["next_link_present"] = any(
                isinstance(link, dict) and link.get("rel") == "next"
                for link in relations
            )
    return {
        "fields": fields,
        "unknown_field_names_count": len(unknown),
        "rows_with_single_post_link_candidate": len(links),
        "rows_with_conflicting_post_link_candidates": conflicting,
        "distinct_exact_link_candidates": len(set(links)),
        "duplicate_exact_link_candidates": len(links) - len(set(links)),
        "paging": page_info,
        "complete_inventory_verified": False,
    }


class _InventoryAudit:
    """Ephemeral equality checks. Never serialize this accumulator."""

    def __init__(self) -> None:
        self.links: set[str] = set()
        self.page_fingerprints: set[bytes] = set()
        self.rows = 0
        self.link_rows = 0
        self.conflicting = 0
        self.within_page_duplicates = 0
        self.across_page_duplicates = 0

    def add(self, records: list[dict], paging: object, start: int) -> str | None:
        # Without the requested page index we cannot trust traversal progress.
        if (not isinstance(paging, dict) or type(paging.get("start")) is not int
                or paging["start"] != start):
            return "PAGING_METADATA_INVALID"
        # Ignore paging links and other metadata. Detect replay even with reordered rows.
        fingerprint = sha256(b"".join(sorted(
            sha256(json.dumps(row, sort_keys=True, separators=(",", ":")).encode()).digest()
            for row in records
        ))).digest()
        if fingerprint in self.page_fingerprints:
            return "REPEATED_PAGE"
        self.page_fingerprints.add(fingerprint)
        links, conflicting = _post_link_candidates(records)
        unique = set(links)
        self.rows += len(records)
        self.link_rows += len(links)
        self.conflicting += conflicting
        self.within_page_duplicates += len(links) - len(unique)
        self.across_page_duplicates += len(unique & self.links)
        self.links.update(unique)
        return None


def probe(
    *,
    kind: Literal["dma", "creator"],
    token: str,
    scope: str,
    marketing_version: str | None = None,
    post_urn: str | None = None,
    transport: httpx.BaseTransport | None = None,
    domain: str = "MEMBER_SHARE_INFO",
    authorization: bool = False,
    inspect: bool = False,
    start: int = 0,
    _inventory: _InventoryAudit | None = None,
) -> dict[str, object]:
    """Single documented GET. Scope is operator-attested, not introspected."""
    if not token or any(c.isspace() for c in token):
        raise ValueError("Invalid access token format")
    if _inventory is not None and not inspect:
        raise ValueError("Inventory requires inspection")
    if inspect and (kind != "dma" or authorization or domain != "MEMBER_SHARE_INFO"):
        raise ValueError("Inspection requires the post snapshot")
    if type(start) is not int or start < 0 or (start != 0 and not inspect):
        raise ValueError("Invalid inspection page")
    if kind == "dma":
        if scope not in DMA_SCOPES:
            raise ValueError("A granted personal portability scope is required")
        if domain not in {"PROFILE", "MEMBER_SHARE_INFO"}:
            raise ValueError("Unsupported diagnostic domain")
        endpoint = "/rest/memberAuthorizations" if authorization else "/rest/memberSnapshotData"
        query = "q=memberAndApplication" if authorization else f"q=criteria&domain={domain}"
        version = "202312"
        if inspect:
            query += f"&start={start}"
    elif kind == "creator":
        if authorization:
            raise ValueError("Authorization check requires DMA")
        if scope != CREATOR_SCOPE:
            raise ValueError("Approved creator analytics scope is required")
        if not marketing_version or not VERSION.fullmatch(marketing_version):
            raise ValueError("Provide a currently supported marketing version")
        if not post_urn or not POST_URN.fullmatch(post_urn):
            raise ValueError("Provide a verified own post URN")
        version = marketing_version
        union = "ugc" if post_urn.startswith("urn:li:ugcPost:") else "share"
        endpoint = "/rest/memberCreatorPostAnalytics"
        query = f"q=entity&entity=({union}:{quote(post_urn, safe='')})&queryType=IMPRESSION&aggregation=TOTAL"
    else:
        raise ValueError("Unsupported probe")

    report: dict[str, object] = {
        "probe": kind, "version": version, "scope_attested": scope,
        "demographics": "NOT_DOCUMENTED", "stored": False,
    }
    if kind == "dma":
        report["check"] = "authorization" if authorization else domain
    if inspect:
        report["check"] = "inspect"
        report["requested_start"] = start
    # Fixed origin/path, no user-controlled URL and no redirects. Environment
    # proxies disabled so auth is not inadvertently sent to another service.
    try:
        with httpx.Client(timeout=20, follow_redirects=False, trust_env=False,
                          transport=transport) as client:
            with client.stream("GET", f"{API_ORIGIN}{endpoint}?{query}",
                               headers={"Authorization": f"Bearer {token}",
                                        "LinkedIn-Version": version,
                                        "X-Restli-Protocol-Version": "2.0.0",
                                        "Accept": "application/json"}) as response:
                status = response.status_code
                report["http_status"] = status
                if status in {401, 403}:
                    return {**report, "status": "NOT_GRANTED"}
                if status == 429:
                    return {**report, "status": "RATE_LIMITED"}
                if status >= 500:
                    return {**report, "status": "TEMP_UNAVAILABLE"}
                if status not in {200, 404}:
                    return {**report, "status": "REQUEST_REJECTED"}
                body = bytearray()
                for chunk in response.iter_bytes():
                    if len(body) + len(chunk) > MAX_BODY_BYTES:
                        return {**report, "status": "RESPONSE_TOO_LARGE"}
                    body.extend(chunk)
                try:
                    data = json.loads(body)
                except (ValueError, UnicodeError):
                    return {**report, "status": "RESOURCE_NOT_FOUND" if status == 404 else "INVALID_RESPONSE"}
    except httpx.HTTPError:
        # Never log HTTP exceptions, request URLs, headers or response bodies.
        return {**report, "status": "TRANSPORT_ERROR"}

    if status == 404:
        message = data.get("message") if isinstance(data, dict) else None
        normalized = message.strip().lower().rstrip(".") if isinstance(message, str) else ""
        missing = "no data found" in normalized
        if inspect:
            report["snapshot_terminal_signal"] = normalized in {
                "no data found for this memberid",
                "no data found for this domain and memberid",
            }
        return {**report, "status": "NO_DATA_FOUND" if missing else "RESOURCE_NOT_FOUND"}
    if not isinstance(data, dict) or not isinstance(data.get("elements"), list):
        return {**report, "status": "INVALID_RESPONSE"}
    elements = data["elements"]
    if authorization:
        if not all(isinstance(e, dict) for e in elements):
            return {**report, "status": "INVALID_RESPONSE"}
        active = [e for e in elements if isinstance(e.get("memberComplianceScopes"), list)
                  and "DMA" in e["memberComplianceScopes"]]
        times = [e["regulatedAt"] for e in active
                 if type(e.get("regulatedAt")) is int and e["regulatedAt"] > 0]
        return {**report, "status": "DMA_AUTHORIZATION_VERIFIED" if active else "DMA_NOT_FOUND",
                "authorizations": len(elements), "dma_active": bool(active),
                "regulated_at_ms": min(times) if times else None}
    if kind == "dma":
        if not elements:
            return {**report, "status": "EMPTY_OR_NOT_READY"}
        if len(elements) != 1 or not isinstance(elements[0], dict):
            return {**report, "status": "INVALID_RESPONSE"}
        entry = elements[0]
        if entry.get("snapshotDomain") != domain:
            return {**report, "status": "UNEXPECTED_DOMAIN"}
        records = entry.get("snapshotData")
        if not isinstance(records, list) or not all(isinstance(row, dict) for row in records):
            return {**report, "status": "INVALID_RESPONSE"}
        # Only report shape and count; no record values or arbitrary keys.
        if not records:
            return {**report, "status": "EMPTY_OR_NOT_READY"}
        if _inventory is not None:
            problem = _inventory.add(records, data.get("paging"), start)
            if problem:
                return {**report, "status": problem}
        return {**report, "status": "SNAPSHOT_RESPONSE_VERIFIED",
                "records_on_page": len(records), "pagination_tested": False,
                "post_identity_tested": False,
                **({"inspection": _schema_summary(records, data.get("paging"))} if inspect else {})}

    if not elements:
        return {**report, "status": "EMPTY_OR_NOT_READY"}
    if len(elements) != 1 or not isinstance(elements[0], dict):
        return {**report, "status": "INVALID_RESPONSE"}
    item = elements[0]
    target = item.get("targetEntity")
    target_ok = target == post_urn or (isinstance(target, dict) and target == {union: post_urn})
    metric_type = item.get("metricType")
    if isinstance(metric_type, dict):
        metric_type = metric_type.get("com.linkedin.adsexternalapi.memberanalytics.v1.CreatorPostAnalyticsMetricTypeV1") if len(metric_type) == 1 else None
    if (not target_ok or metric_type != "IMPRESSION"
            or type(item.get("count")) is not int or item["count"] < 0
            or item.get("dateRange") is not None):
        return {**report, "status": "INVALID_RESPONSE"}
    return {**report, "status": "IMPRESSION_RESPONSE_VERIFIED",
            "metric": "IMPRESSION", "native_ui_comparison_tested": False}


def scan_inventory(
    *, token: str, scope: str, max_requests: int = DEFAULT_INVENTORY_REQUESTS,
    transport: httpx.BaseTransport | None = None,
) -> dict[str, object]:
    """Bounded manual scan; never follows response links, retries or persists."""
    if type(max_requests) is not int or not 1 <= max_requests <= MAX_INVENTORY_REQUESTS:
        raise ValueError("Invalid inventory request budget")
    audit = _InventoryAudit()
    pages: list[dict[str, object]] = []
    status = "REQUEST_BUDGET_EXHAUSTED"
    terminal = False
    for start in range(max_requests):
        before = len(audit.links)
        report = probe(kind="dma", token=token, scope=scope, inspect=True,
                       start=start, transport=transport, _inventory=audit)
        page = {"start": start, "status": report["status"]}
        if "http_status" in report:
            page["http_status"] = report["http_status"]
        if report["status"] == "SNAPSHOT_RESPONSE_VERIFIED":
            inspection = report["inspection"]
            page.update({
                "records": report["records_on_page"],
                "distinct_exact_link_candidates": inspection["distinct_exact_link_candidates"],
                "new_exact_link_candidates": len(audit.links) - before,
                "paging": inspection["paging"],
            })
            pages.append(page)
            continue
        pages.append(page)
        if report["status"] == "NO_DATA_FOUND" and report.get("snapshot_terminal_signal") is True and audit.rows:
            terminal = True
            status = "PAGINATION_END_OBSERVED"
        else:
            status = str(report["status"])
        break
    return {
        "check": "inventory", "probe": "dma", "version": "202312",
        "scope_attested": scope, "demographics": "NOT_DOCUMENTED", "stored": False,
        "status": status, "request_budget": max_requests, "requests_made": len(pages),
        "pages_accepted": len(audit.page_fingerprints), "pages": pages,
        "records_scanned": audit.rows, "rows_with_single_post_link_candidate": audit.link_rows,
        "rows_with_conflicting_post_link_candidates": audit.conflicting,
        "rows_without_post_link_candidate": audit.rows - audit.link_rows - audit.conflicting,
        "distinct_exact_link_candidates": len(audit.links),
        "duplicate_exact_link_candidates": audit.link_rows - len(audit.links),
        "within_page_duplicate_candidates": audit.within_page_duplicates,
        "across_page_duplicate_candidates": audit.across_page_duplicates,
        "terminal_page_observed": terminal, "pagination_tested": terminal,
        "complete_inventory_verified": False, "post_identity_tested": False,
    }


def token_from_env_file(path: Path) -> str:
    """Load a single token from a local .env; never return it in diagnostics."""
    if not path.is_file():
        raise ValueError("Token .env file is missing")
    if path.is_symlink():
        raise ValueError("Refusing symlinked token file")
    values = dotenv_values(path, interpolate=False)
    token = values.get("LINKEDIN_ACCESS_TOKEN")
    if (not isinstance(token, str) or not token or any(c.isspace() for c in token)
            or "$" in token or "{" in token or "}" in token):
        raise ValueError("Missing or invalid LINKEDIN_ACCESS_TOKEN in .env")
    return token


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Explicit, redacted official LinkedIn API probe")
    parser.add_argument("kind", choices=["dma", "creator"])
    parser.add_argument("--scope", required=True, choices=sorted(DMA_SCOPES | {CREATOR_SCOPE}))
    parser.add_argument("--marketing-version")
    parser.add_argument("--domain", choices=["PROFILE", "MEMBER_SHARE_INFO"], default="MEMBER_SHARE_INFO")
    parser.add_argument("--check", choices=["snapshot", "authorization", "doctor", "inspect", "inventory"], default="snapshot")
    parser.add_argument("--start", type=int, default=0, help="Inspect a single snapshot page (default 0)")
    parser.add_argument("--max-requests", type=int, default=None,
                        help="Inventory request budget (default 8, max 20; includes end probe)")
    parser.add_argument("--env-file", type=Path, metavar="PATH",
                        help="Read LINKEDIN_ACCESS_TOKEN from a local .env file (never printed)")
    parser.add_argument("--confirm-authorized", action="store_true",
                        help="Confirm actual product grant, member consent and terms review")
    args = parser.parse_args(argv)
    if not args.confirm_authorized or not sys.stdin.isatty():
        print("Probe requires explicit authorization confirmation and an interactive terminal.")
        return 2
    if args.kind == "creator" and args.scope != CREATOR_SCOPE:
        print("Creator access requires its approved scope.")
        return 2
    if args.kind == "dma" and args.scope not in DMA_SCOPES:
        print("DMA access requires a granted personal portability scope.")
        return 2
    if args.start < 0 or (args.start != 0 and args.check != "inspect") or (
        args.check in {"inspect", "inventory"} and (args.kind != "dma" or args.domain != "MEMBER_SHARE_INFO")
    ) or (args.max_requests is not None and (args.check != "inventory" or
          not 1 <= args.max_requests <= MAX_INVENTORY_REQUESTS)):
        print("Inspection requires a valid DMA post snapshot page.")
        return 2
    try:
        urn = getpass("Verified own post URN (not logged): ") if args.kind == "creator" else None
        token = (token_from_env_file(args.env_file)
                 if args.env_file else getpass("Official portal access token (not logged): "))
        if args.check != "snapshot" and args.kind != "dma":
            raise ValueError("DMA diagnostic required")
        if args.check == "inventory":
            report = scan_inventory(token=token, scope=args.scope,
                                    max_requests=args.max_requests or DEFAULT_INVENTORY_REQUESTS)
            print(json.dumps(report, sort_keys=True))
            return 0 if report["terminal_page_observed"] else 1
        if args.check == "doctor":
            reports = [probe(kind="dma", token=token, scope=args.scope, authorization=True)]
            if reports[0]["status"] == "DMA_AUTHORIZATION_VERIFIED":
                for domain in ("PROFILE", "MEMBER_SHARE_INFO"):
                    reports.append(probe(kind="dma", token=token, scope=args.scope, domain=domain))
                    if reports[-1]["status"] in {"NOT_GRANTED", "RATE_LIMITED", "TEMP_UNAVAILABLE", "TRANSPORT_ERROR"}:
                        break
            print(json.dumps({"checks": reports, "stored": False}, sort_keys=True))
            return 0 if len(reports) == 3 and all(str(r["status"]).endswith("_VERIFIED") for r in reports) else 1
        report = probe(kind=args.kind, token=token, scope=args.scope,
                       marketing_version=args.marketing_version, post_urn=urn,
                       domain=args.domain, authorization=args.check == "authorization",
                       inspect=args.check == "inspect", start=args.start)
    except (ValueError, EOFError, KeyboardInterrupt):
        print("Probe cancelled or invalid configuration.")
        return 2
    print(json.dumps(report, sort_keys=True))
    return 0 if str(report["status"]).endswith("_VERIFIED") else 1


if __name__ == "__main__":
    raise SystemExit(main())
