import json
from pathlib import Path

import httpx
import pytest

from linkedin_insight.auth.probe import probe, scan_inventory, token_from_env_file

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


def test_token_from_env_file(tmp_path: Path):
    path = tmp_path / ".env"
    path.write_text("LINKEDIN_ACCESS_TOKEN=synthetic-token\n", encoding="utf-8")
    assert token_from_env_file(path) == "synthetic-token"


def test_token_missing_and_empty_env_file(tmp_path: Path):
    path = tmp_path / ".env"
    with pytest.raises(ValueError, match="missing"):
        token_from_env_file(path)
    path.write_text("LINKEDIN_ACCESS_TOKEN=\n", encoding="utf-8")
    with pytest.raises(ValueError, match="Missing or invalid"):
        token_from_env_file(path)


def test_token_file_does_not_interpolate_other_values(tmp_path: Path):
    path = tmp_path / ".env"
    path.write_text(
        "OTHER_VALUE=synthetic-token\n"
        "LINKEDIN_ACCESS_TOKEN=${OTHER_VALUE}\n", encoding="utf-8"
    )
    with pytest.raises(ValueError, match="Missing or invalid"):
        token_from_env_file(path)


def test_reject_symlinked_env_file(tmp_path: Path):
    target = tmp_path / "secret"
    target.write_text("LINKEDIN_ACCESS_TOKEN=synthetic-token\n", encoding="utf-8")
    link = tmp_path / ".env"
    link.symlink_to(target)
    with pytest.raises(ValueError, match="symlink"):
        token_from_env_file(link)


def test_inspect_schema_redaction_and_paging():
    private = "synthetic-secret"
    link = "https://www.linkedin.com/feed/update/urn:li:activity:123"
    def handle(req):
        assert req.method == "GET"
        assert req.url.host == "api.linkedin.com"
        assert req.url.params["domain"] == "MEMBER_SHARE_INFO"
        assert req.url.params["start"] == "1"
        return httpx.Response(200, json={
            "elements": [{"snapshotDomain": "MEMBER_SHARE_INFO", "snapshotData": [
                {"Date": private, "ShareLink": link, "ShareCommentary": private,
                 "Impressions": 0, private: private},
                {"ShareLink": link, "ShareCommentary": "", "Impressions": None},
                {"ShareLink": link, "postUrl": private},
                {"SharedUrl": private, "Visibility": False},
            ]}],
            "paging": {"start": 1, "count": 10, "total": 3,
                       "links": [{"rel": "next", "href": "https://example.invalid/" + private}]},
        })
    result = probe(kind="dma", token="synthetic-token", scope=DMA, inspect=True,
                   start=1, transport=httpx.MockTransport(handle))
    assert result["status"] == "SNAPSHOT_RESPONSE_VERIFIED"
    assert result["check"] == "inspect"
    assert result["requested_start"] == 1
    assert result["records_on_page"] == 4
    summary = result["inspection"]
    assert summary["fields"]["ShareCommentary"] == {"present": 2, "nonempty": 1, "types": ["str"]}
    assert summary["fields"]["Impressions"] == {"present": 2, "nonempty": 1, "types": ["NoneType", "int"]}
    assert summary["fields"]["Visibility"]["nonempty"] == 1
    assert summary["unknown_field_names_count"] == 1
    assert summary["rows_with_single_post_link_candidate"] == 2
    assert summary["rows_with_conflicting_post_link_candidates"] == 1
    assert summary["distinct_exact_link_candidates"] == 1
    assert summary["duplicate_exact_link_candidates"] == 1
    assert summary["paging"] == {"metadata_present": True, "start": 1, "count": 10,
                                 "total": 3, "next_link_present": True}
    assert summary["complete_inventory_verified"] is False
    assert result["pagination_tested"] is False
    assert result["post_identity_tested"] is False
    assert result["demographics"] == "NOT_DOCUMENTED"
    output = json.dumps(result)
    for secret in (link, private, "example.invalid", "synthetic-token"):
        assert secret not in output


@pytest.mark.parametrize("kwargs", [
    {"domain": "PROFILE", "inspect": True},
    {"authorization": True, "inspect": True},
    {"start": -1, "inspect": True},
    {"start": 1},
    {"start": True, "inspect": True},
])
def test_invalid_inspection_does_not_call_api(kwargs):
    with pytest.raises(ValueError):
        probe(kind="dma", token="synthetic-token", scope=DMA, **kwargs,
              transport=httpx.MockTransport(lambda req: pytest.fail("unexpected request")))


@pytest.mark.parametrize(("response", "expected"), [
    (httpx.Response(404, json={"message": "No data found for this domain and memberId."}), "NO_DATA_FOUND"),
    (httpx.Response(404, json={"message": "synthetic-sensitive-error"}), "RESOURCE_NOT_FOUND"),
    (httpx.Response(404, text="<html>synthetic-sensitive-error</html>"), "RESOURCE_NOT_FOUND"),
])
def test_404_classification(response, expected):
    report = probe(kind="dma", token="synthetic-token", scope=DMA,
                   transport=httpx.MockTransport(lambda req: response))
    assert report["status"] == expected
    assert "synthetic-sensitive-error" not in json.dumps(report)


def test_profile_domain():
    def handle(req):
        assert req.url.params["domain"] == "PROFILE"
        return httpx.Response(200, json={"elements": [
            {"snapshotDomain": "PROFILE", "snapshotData": [{"First Name": "synthetic-private-value"}]}
        ]})
    report = probe(kind="dma", token="synthetic-token", scope=DMA, domain="PROFILE",
                   transport=httpx.MockTransport(handle))
    assert report["check"] == "PROFILE"
    assert report["status"] == "SNAPSHOT_RESPONSE_VERIFIED"
    assert "synthetic-private-value" not in json.dumps(report)


@pytest.mark.parametrize(("elements", "status"), [
    ([{"memberComplianceScopes": ["DMA"], "regulatedAt": 123,
       "memberComplianceAuthorizationKey": {"member": "synthetic-private-value"}}],
     "DMA_AUTHORIZATION_VERIFIED"),
    ([], "DMA_NOT_FOUND"),
])
def test_authorization_check(elements, status):
    def handle(req):
        assert req.method == "GET"
        assert req.url.path == "/rest/memberAuthorizations"
        assert req.url.params["q"] == "memberAndApplication"
        return httpx.Response(200, json={"elements": elements})
    report = probe(kind="dma", token="synthetic-token", scope=DMA, authorization=True,
                   transport=httpx.MockTransport(handle))
    assert report["status"] == status
    assert report["dma_active"] is bool(elements)
    assert "synthetic-private-value" not in json.dumps(report)


def test_inspect_cli(tmp_path, monkeypatch, capsys):
    from linkedin_insight.auth import probe as module
    path = tmp_path / ".env"
    path.write_text("LINKEDIN_ACCESS_TOKEN=synthetic-token\n", encoding="utf-8")
    monkeypatch.setattr(module.sys.stdin, "isatty", lambda: True)
    def fake_probe(**kwargs):
        assert kwargs["inspect"] is True
        assert kwargs["start"] == 2
        assert kwargs["token"] == "synthetic-token"
        return {"status": "SNAPSHOT_RESPONSE_VERIFIED", "stored": False}
    monkeypatch.setattr(module, "probe", fake_probe)
    assert module.main(["dma", "--scope", DMA, "--confirm-authorized", "--env-file",
                        str(path), "--check", "inspect", "--start", "2"]) == 0
    assert "synthetic-token" not in capsys.readouterr().out


@pytest.mark.parametrize("authorization_ok", [True, False])
def test_doctor_gates_snapshot_requests(tmp_path, monkeypatch, capsys, authorization_ok):
    from linkedin_insight.auth import probe as module
    path = tmp_path / ".env"
    path.write_text("LINKEDIN_ACCESS_TOKEN=synthetic-token\n", encoding="utf-8")
    monkeypatch.setattr(module.sys.stdin, "isatty", lambda: True)
    calls = []
    def fake_probe(**kwargs):
        calls.append(kwargs)
        if kwargs.get("authorization"):
            return {"status": "DMA_AUTHORIZATION_VERIFIED" if authorization_ok else "DMA_NOT_FOUND"}
        return {"status": "SNAPSHOT_RESPONSE_VERIFIED"}
    monkeypatch.setattr(module, "probe", fake_probe)
    code = module.main(["dma", "--scope", DMA, "--confirm-authorized",
                        "--env-file", str(path), "--check", "doctor"])
    assert code == (0 if authorization_ok else 1)
    assert len(calls) == (3 if authorization_ok else 1)
    assert len(json.loads(capsys.readouterr().out)["checks"]) == len(calls)


def _snapshot_page(start, rows, *, paging=True):
    payload = {"elements": [{"snapshotDomain": "MEMBER_SHARE_INFO", "snapshotData": rows}]}
    if paging:
        payload["paging"] = {"start": start, "count": 10, "total": 1,
                             "links": [{"rel": "next", "href": "https://example.invalid/synthetic-secret"}]}
    return httpx.Response(200, json=payload)


def test_inventory_cross_page_dedup_and_documented_end():
    a, b, c = ("https://www.linkedin.com/feed/update/urn:li:activity:" + str(n)
               for n in (100, 200, 300))
    calls = []
    def handle(req):
        assert req.method == "GET"
        assert req.url.host == "api.linkedin.com"
        assert req.url.path == "/rest/memberSnapshotData"
        assert req.url.params["domain"] == "MEMBER_SHARE_INFO"
        start = int(req.url.params["start"])
        calls.append(start)
        if start == 0:
            return _snapshot_page(0, [{"ShareLink": a}, {"ShareLink": a}, {"ShareLink": b}])
        if start == 1:
            return _snapshot_page(1, [{"ShareLink": a}, {"ShareLink": c},
                                      {"ShareLink": c}, {"SharedUrl": "synthetic-secret"},
                                      {"ShareLink": a, "postUrl": b}])
        return httpx.Response(404, json={"message": "No data found for this memberId"})
    report = scan_inventory(token="synthetic-token", scope=DMA,
                            transport=httpx.MockTransport(handle))
    assert calls == [0, 1, 2]  # misleading total=1 and off-origin links ignored
    assert report["status"] == "PAGINATION_END_OBSERVED"
    assert report["records_scanned"] == 8
    assert report["pages_accepted"] == 2
    assert report["requests_made"] == 3
    assert report["distinct_exact_link_candidates"] == 3
    assert report["duplicate_exact_link_candidates"] == 3
    assert report["within_page_duplicate_candidates"] == 2
    assert report["across_page_duplicate_candidates"] == 1
    assert report["rows_without_post_link_candidate"] == 1
    assert report["rows_with_conflicting_post_link_candidates"] == 1
    assert report["terminal_page_observed"] is True
    assert report["pagination_tested"] is True
    assert report["complete_inventory_verified"] is False
    assert report["post_identity_tested"] is False
    assert report["pages"][1]["new_exact_link_candidates"] == 1
    output = json.dumps(report)
    for secret in (a, b, c, "synthetic-secret", "example.invalid", "synthetic-token"):
        assert secret not in output


@pytest.mark.parametrize(("which", "expected"), [
    ("repeat", "REPEATED_PAGE"), ("wrong_index", "PAGING_METADATA_INVALID"),
    ("no_paging", "PAGING_METADATA_INVALID"), ("rate_limit", "RATE_LIMITED"),
    ("auth", "NOT_GRANTED"), ("generic_404", "RESOURCE_NOT_FOUND"),
    ("unrecognized_no_data", "NO_DATA_FOUND"), ("empty", "EMPTY_OR_NOT_READY"),
])
def test_inventory_stops_on_ambiguity_or_failure(which, expected):
    calls = []
    def handle(req):
        start = int(req.url.params["start"])
        calls.append(start)
        rows = [{"ShareLink": "synthetic-a"}, {"ShareLink": "synthetic-b"}]
        if start == 0:
            return _snapshot_page(0, rows)
        if which == "repeat":
            return _snapshot_page(1, list(reversed(rows)))
        if which == "wrong_index":
            return _snapshot_page(0, [{"ShareLink": "synthetic-c"}])
        if which == "no_paging":
            return _snapshot_page(1, [{"ShareLink": "synthetic-c"}], paging=False)
        if which == "rate_limit":
            return httpx.Response(429)
        if which == "auth":
            return httpx.Response(401)
        if which == "generic_404":
            return httpx.Response(404, json={"message": "Unknown resource"})
        if which == "unrecognized_no_data":
            return httpx.Response(404, json={"message": "No data found for a different object"})
        return httpx.Response(200, json={"elements": []})
    report = scan_inventory(token="synthetic-token", scope=DMA, transport=httpx.MockTransport(handle))
    assert calls == [0, 1]
    assert report["status"] == expected
    assert report["records_scanned"] == 2
    assert report["pages_accepted"] == 1
    assert report["terminal_page_observed"] is False
    assert report["complete_inventory_verified"] is False


def test_inventory_first_page_404_not_completion():
    report = scan_inventory(token="synthetic-token", scope=DMA,
        transport=httpx.MockTransport(lambda req: httpx.Response(404, json={
            "message": "No data found for this domain and memberId."
        })))
    assert report["status"] == "NO_DATA_FOUND"
    assert report["requests_made"] == 1
    assert report["terminal_page_observed"] is False


def test_inventory_bounded_request_budget():
    calls = []
    def handle(req):
        start = int(req.url.params["start"])
        calls.append(start)
        return _snapshot_page(start, [{"ShareLink": "synthetic-" + str(start)}])
    report = scan_inventory(token="synthetic-token", scope=DMA, max_requests=2,
                            transport=httpx.MockTransport(handle))
    assert calls == [0, 1]
    assert report["status"] == "REQUEST_BUDGET_EXHAUSTED"
    assert report["distinct_exact_link_candidates"] == 2
    assert report["terminal_page_observed"] is False


@pytest.mark.parametrize("budget", [0, -1, 21, True])
def test_inventory_rejects_bad_budget(budget):
    with pytest.raises(ValueError):
        scan_inventory(token="synthetic-token", scope=DMA, max_requests=budget,
                       transport=httpx.MockTransport(lambda req: pytest.fail("unexpected request")))


def test_inventory_cli(tmp_path, monkeypatch, capsys):
    from linkedin_insight.auth import probe as module
    path = tmp_path / ".env"
    path.write_text("LINKEDIN_ACCESS_TOKEN=synthetic-token\n", encoding="utf-8")
    monkeypatch.setattr(module.sys.stdin, "isatty", lambda: True)
    def fake_scan(**kwargs):
        assert kwargs["max_requests"] == 5
        assert kwargs["token"] == "synthetic-token"
        return {"status": "PAGINATION_END_OBSERVED", "terminal_page_observed": True}
    monkeypatch.setattr(module, "scan_inventory", fake_scan)
    assert module.main(["dma", "--scope", DMA, "--confirm-authorized", "--env-file",
                        str(path), "--check", "inventory", "--max-requests", "5"]) == 0
    assert "synthetic-token" not in capsys.readouterr().out
