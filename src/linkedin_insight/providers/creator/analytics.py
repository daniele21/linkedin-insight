"""Documented memberCreatorPostAnalytics lifetime metric adapter.

Only HTTPX MockTransport is accepted until product access, token lifecycle,
and data-use gates are implemented and reviewed. No real network requests.
"""
from __future__ import annotations

from collections.abc import Sequence
import re
from urllib.parse import quote

import httpx

from ...domain.models import (
    Aggregation, Availability, Capture, Cursor, Observation, PostRef, Source, Window,
)
from ...domain.ports import UnsupportedCapability

METRICS = frozenset({
    "IMPRESSION", "MEMBERS_REACHED", "RESHARE", "REACTION", "COMMENT",
    "POST_SAVE", "POST_SEND", "LINK_CLICKS", "PREMIUM_CTA_CLICKS",
    "FOLLOWER_GAINED_FROM_CONTENT", "PROFILE_VIEW_FROM_CONTENT",
})
METRIC_UNION = "com.linkedin.adsexternalapi.memberanalytics.v1.CreatorPostAnalyticsMetricTypeV1"
ENDPOINT = "https://api.linkedin.com/rest/memberCreatorPostAnalytics"
URN_PATTERN = re.compile(r"urn:li:(share|ugcPost):[0-9]+")
VERSION_PATTERN = re.compile(r"20[0-9]{2}(0[1-9]|1[0-2])")


class CreatorResponseError(RuntimeError):
    """Redacted failure; do not attach request or response bodies."""


def parse_lifetime_metric(payload: object, metric: str,
                          urn: str | None) -> tuple[int | None, Availability]:
    if not isinstance(payload, dict) or not isinstance(payload.get("elements"), list):
        raise CreatorResponseError("invalid response envelope")
    elements = payload["elements"]
    if not elements:
        return None, Availability.NOT_REPORTED
    if len(elements) != 1 or not isinstance(elements[0], dict):
        raise CreatorResponseError("unexpected total aggregation response")
    item = elements[0]
    value = item.get("count")
    returned_metric = item.get("metricType")
    if isinstance(returned_metric, dict):
        returned_metric = returned_metric.get(METRIC_UNION) if len(returned_metric) == 1 else None
    if returned_metric != metric:
        raise CreatorResponseError("returned metric differs from requested metric")
    if item.get("dateRange") is not None:
        raise CreatorResponseError("unexpected time range for lifetime query")
    if type(value) is not int or value < 0:
        raise CreatorResponseError("invalid metric count")
    target = item.get("targetEntity")
    if urn is None:
        if target is not None:
            raise CreatorResponseError("unexpected post entity for aggregate query")
    else:
        variant = "ugc" if urn.startswith("urn:li:ugcPost:") else "share"
        if target != urn and target != {variant: urn}:
            raise CreatorResponseError("returned post differs from requested post")
    return value, Availability.AVAILABLE


class MockCreatorProvider:
    """API contract adapter: synthetic requests and fixtures, no real token."""
    def __init__(self, *, account_id: str, api_version: str,
                 transport: httpx.MockTransport, metrics: Sequence[str] = tuple(sorted(METRICS))):
        if not isinstance(transport, httpx.MockTransport):
            raise PermissionError("Live transport disabled before G1/G2")
        if not isinstance(account_id, str) or not account_id.startswith("synthetic-"):
            raise ValueError("Synthetic account required")
        if not VERSION_PATTERN.fullmatch(api_version):
            raise ValueError("Explicit YYYYMM API version required")
        if not set(metrics) <= METRICS:
            raise ValueError("Only documented metric names may be configured")
        self.account_id = account_id
        self.api_version = api_version
        self.transport = transport
        self.metrics = frozenset(metrics)

    def capabilities(self) -> dict[str, Availability]:
        # AVAILABLE means supported by this mock adapter, not granted in production.
        return {"discover_posts": Availability.UNSUPPORTED,
                "fetch_metrics": Availability.AVAILABLE,
                "fetch_demographics": Availability.UNSUPPORTED,
                "poll_changes": Availability.UNSUPPORTED}

    def discover_posts(self):
        raise UnsupportedCapability(Availability.UNSUPPORTED)

    def poll_changes(self, cursor: Cursor):
        raise UnsupportedCapability(Availability.UNSUPPORTED)

    def fetch_demographics(self, post: PostRef, capture: Capture):
        raise UnsupportedCapability(Availability.UNSUPPORTED)

    def fetch_metrics(self, account_id: str, post: PostRef | None,
                      metrics: Sequence[str], window: Window,
                      capture: Capture) -> Sequence[Observation]:
        if account_id != self.account_id:
            raise ValueError("Synthetic account mismatch")
        if len(set(metrics)) != len(metrics):
            raise ValueError("Duplicate requested metrics")
        urn = None
        if post is not None:
            if post.account_id != account_id or post.provider != "linkedin":
                raise ValueError("Post identity mismatch")
            urn = post.urn
            if urn is None or not URN_PATTERN.fullmatch(urn):
                raise ValueError("Verified share or ugcPost URN required; no guessed identities")
        source = Source(provider="linkedin", endpoint="memberCreatorPostAnalytics",
                        api_version=self.api_version, provenance="synthetic REST.li fixture")
        result = []
        blocked: Availability | None = None
        with httpx.Client(transport=self.transport, follow_redirects=False,
                          trust_env=False, timeout=15) as client:
            for metric in metrics:
                value = None
                if metric not in self.metrics or window.aggregation != Aggregation.LIFETIME:
                    status = Availability.UNSUPPORTED
                elif blocked is not None:
                    status = blocked
                else:
                    query = "q=me" if urn is None else (
                        "q=entity&entity=(" + ("ugc" if urn.startswith("urn:li:ugcPost:") else "share")
                        + ":" + quote(urn, safe="") + ")")
                    query += "&queryType=" + metric + "&aggregation=TOTAL"
                    try:
                        response = client.get(ENDPOINT + "?" + query,
                            headers={"Authorization": "Bearer synthetic-token",
                                     "LinkedIn-Version": self.api_version,
                                     "X-Restli-Protocol-Version": "2.0.0",
                                     "Accept": "application/json"})
                    except httpx.HTTPError:
                        blocked = status = Availability.TEMP_UNAVAILABLE
                    else:
                        code = response.status_code
                        if code in {401, 403}:
                            blocked = status = Availability.NOT_GRANTED
                        elif code == 429 or code >= 500:
                            blocked = status = Availability.TEMP_UNAVAILABLE
                        elif code != 200:
                            raise CreatorResponseError(f"request rejected: HTTP {code}")
                        else:
                            try:
                                payload = response.json()
                            except ValueError:
                                raise CreatorResponseError("invalid JSON response") from None
                            value, status = parse_lifetime_metric(payload, metric, urn)
                result.append(Observation(account_id=account_id, post=post, metric=metric,
                                          value=value, source=source, window=window,
                                          capture=capture, availability=status))
        return tuple(result)
