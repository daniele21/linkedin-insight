from datetime import datetime, timedelta, timezone

import httpx
import pytest

from linkedin_insight.domain.models import Aggregation, Availability, Capture, PostRef, Window
from linkedin_insight.domain.ports import UnsupportedCapability
from linkedin_insight.providers.creator.analytics import (
    CreatorResponseError, METRIC_UNION, MockCreatorProvider, parse_lifetime_metric,
)

NOW = datetime(2026, 1, 1, tzinfo=timezone.utc)
ACCOUNT = "synthetic-account"
URN = "urn:li:share:123"
POST = PostRef(provider="linkedin", account_id=ACCOUNT, post_id="123", urn=URN, identity_source="fixture")
CAPTURE = Capture(run_id="synthetic-run", captured_at=NOW)
WINDOW = Window(aggregation=Aggregation.LIFETIME)


def provider(handler):
    return MockCreatorProvider(account_id=ACCOUNT, api_version="202610",
                               transport=httpx.MockTransport(handler))


@pytest.mark.parametrize("union", [False, True])
def test_restli_normalization_and_scope(union):
    calls = []
    def handle(req):
        calls.append(req.url.params["q"])
        assert req.url.host == "api.linkedin.com"
        assert req.url.params["aggregation"] == "TOTAL"
        assert req.headers["LinkedIn-Version"] == "202610"
        assert req.url.params["queryType"] == "IMPRESSION"
        metric = {METRIC_UNION: "IMPRESSION"} if union else "IMPRESSION"
        row = {"count": 0, "metricType": metric}
        if req.url.params["q"] == "entity":
            assert req.url.params["entity"] == "(share:urn:li:share:123)"
            row["targetEntity"] = {"share": URN}
        return httpx.Response(200, json={"elements": [row]})
    p = provider(handle)
    post_obs = p.fetch_metrics(ACCOUNT, POST, ["IMPRESSION"], WINDOW, CAPTURE)[0]
    account_obs = p.fetch_metrics(ACCOUNT, None, ["IMPRESSION"], WINDOW, CAPTURE)[0]
    assert post_obs.value == 0 and post_obs.availability == Availability.AVAILABLE
    assert account_obs.post is None and account_obs.observation_id != post_obs.observation_id
    assert calls == ["entity", "me"]


@pytest.mark.parametrize(("http_status", "availability"), [
    (401, Availability.NOT_GRANTED), (403, Availability.NOT_GRANTED),
    (429, Availability.TEMP_UNAVAILABLE), (503, Availability.TEMP_UNAVAILABLE),
])
def test_stop_after_blocked_response(http_status, availability):
    calls = []
    def handle(req):
        calls.append(req.url.params["queryType"])
        return httpx.Response(http_status, text="synthetic-sensitive-error")
    obs = provider(handle).fetch_metrics(ACCOUNT, POST, ["IMPRESSION", "REACTION"], WINDOW, CAPTURE)
    assert calls == ["IMPRESSION"]
    assert all(o.value is None and o.availability == availability for o in obs)


def test_unsupported_no_requests():
    def handle(req):
        pytest.fail("unexpected request")
    p = provider(handle)
    obs = p.fetch_metrics(ACCOUNT, POST, ["DEMOGRAPHICS"], WINDOW, CAPTURE)[0]
    assert obs.availability == Availability.UNSUPPORTED and obs.value is None
    window = Window(aggregation=Aggregation.DAILY, start=NOW-timedelta(days=1), end=NOW)
    obs = p.fetch_metrics(ACCOUNT, POST, ["IMPRESSION"], window, CAPTURE)[0]
    assert obs.availability == Availability.UNSUPPORTED
    with pytest.raises(UnsupportedCapability):
        p.fetch_demographics(POST, CAPTURE)


def test_empty_is_not_zero():
    assert parse_lifetime_metric({"elements": []}, "IMPRESSION", URN) == (
        None, Availability.NOT_REPORTED)


@pytest.mark.parametrize("row", [
    {"count": True, "metricType": "IMPRESSION", "targetEntity": URN},
    {"count": 3, "metricType": "REACTION", "targetEntity": URN},
    {"count": 3, "metricType": "IMPRESSION", "targetEntity": "urn:li:share:456"},
    {"count": 3, "metricType": "IMPRESSION", "targetEntity": URN, "dateRange": {}},
])
def test_mismatched_response_rejected(row):
    with pytest.raises(CreatorResponseError):
        parse_lifetime_metric({"elements": [row]}, "IMPRESSION", URN)


def test_live_transport_refused():
    with pytest.raises(PermissionError):
        MockCreatorProvider(account_id=ACCOUNT, api_version="202610", transport=None)
