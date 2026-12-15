import json

import httpx
import pytest

from linkedin_insight.auth.probe import probe

DMA = "r_dma_portability_member"
CREATOR = "r_member_postAnalytics"
URN = "urn:li:ugcPost:123"


def test_dma_redacted_and_fixed_domain():
    def handle(req):
        assert req.method == "GET"
        assert req.url.host == "api.linkedin.com"
        assert req.url.path == "/rest/memberSnapshotData"
        assert req.url.params["domain"] == "MEMBER_SHARE_INFO"
        assert req.headers["LinkedIn-Version"] == "202312"
        assert req.headers["Authorization"] == "Bearer synthetic-token"
        return httpx.Response(200, json={"elements": [{"snapshotDomain": "MEMBER_SHARE_INFO",
                                                        "snapshotData": [{"Text": "synthetic-private-value"}]}]})
    report = probe(kind="dma", token="synthetic-token", scope=DMA,
                   transport=httpx.MockTransport(handle))
    assert report["status"] == "SNAPSHOT_RESPONSE_VERIFIED"
    assert report["post_identity_tested"] is False
    assert "synthetic-private-value" not in json.dumps(report)
    assert "synthetic-token" not in json.dumps(report)


def test_wrong_scope_no_request():
    def handle(req):
        pytest.fail("Unauthorized request")
    with pytest.raises(ValueError):
        probe(kind="dma", token="synthetic-token", scope=CREATOR,
              transport=httpx.MockTransport(handle))


@pytest.mark.parametrize(("status", "expected"), [(401, "NOT_GRANTED"), (403, "NOT_GRANTED"),
                                                  (429, "RATE_LIMITED"), (503, "TEMP_UNAVAILABLE")])
def test_fail_closed(status, expected):
    def handle(req):
        return httpx.Response(status, text="synthetic-sensitive-error")
    report = probe(kind="dma", token="synthetic-token", scope=DMA,
                   transport=httpx.MockTransport(handle))
    assert report["status"] == expected
    assert "synthetic-sensitive-error" not in json.dumps(report)


def test_does_not_follow_redirect():
    calls = []
    def handle(req):
        calls.append(req.url.host)
        return httpx.Response(302, headers={"Location": "https://example.invalid/"})
    result = probe(kind="dma", token="synthetic-token", scope=DMA,
                   transport=httpx.MockTransport(handle))
    assert calls == ["api.linkedin.com"]
    assert result["status"] == "REQUEST_REJECTED"


def test_empty_not_a_verified_inventory():
    result = probe(kind="dma", token="synthetic-token", scope=DMA,
                   transport=httpx.MockTransport(lambda req: httpx.Response(200, json={"elements": []})))
    assert result["status"] == "EMPTY_OR_NOT_READY"


@pytest.mark.parametrize("metric_type", ["IMPRESSION", {"com.linkedin.adsexternalapi.memberanalytics.v1.CreatorPostAnalyticsMetricTypeV1": "IMPRESSION"}])
def test_creator_restli_entity_and_response(metric_type):
    def handle(req):
        assert req.url.path == "/rest/memberCreatorPostAnalytics"
        assert req.url.params["entity"] == "(ugc:urn:li:ugcPost:123)"
        assert req.url.params["queryType"] == "IMPRESSION"
        assert req.url.params["aggregation"] == "TOTAL"
        return httpx.Response(200, json={"elements": [{"targetEntity": {"ugc": URN},
                                                        "metricType": metric_type, "count": 0}]})
    report = probe(kind="creator", token="synthetic-token", scope=CREATOR,
                   marketing_version="202610", post_urn=URN, transport=httpx.MockTransport(handle))
    assert report["status"] == "IMPRESSION_RESPONSE_VERIFIED"
    assert report["native_ui_comparison_tested"] is False
    assert URN not in json.dumps(report)
