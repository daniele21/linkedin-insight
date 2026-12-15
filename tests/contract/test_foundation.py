from datetime import datetime, timedelta, timezone
import json

import pytest
from pydantic import ValidationError

from linkedin_insight.cli import main
from linkedin_insight.config import Settings
from linkedin_insight.domain.fakes import FakeProvider, FakeSink
from linkedin_insight.domain.models import (
    Aggregation, Availability, Capture, Observation, OutboxItem, PostRef, Window,
)
from linkedin_insight.domain.ports import UnsupportedCapability


def fixtures():
    p = FakeProvider()
    capture = Capture(run_id="run-a", captured_at=datetime(2026, 1, 1, tzinfo=timezone.utc))
    window = Window(aggregation=Aggregation.LIFETIME)
    return p, capture, window


def test_defaults_and_live_gate():
    assert not Settings.from_env({}).live
    for key in ["INSIGHT_LIVE", "INSIGHT_SINK_WRITE", "INSIGHT_PERSIST"]:
        with pytest.raises(ValueError):
            Settings.from_env({key: "true"})
    with pytest.raises(ValueError):
        Settings.from_env({"INSIGHT_LIVE": "1"})


def test_exact_ids():
    with pytest.raises(ValidationError):
        PostRef(provider="fake", account_id="a", post_id=123, identity_source="fixture")
    p = PostRef(provider="fake", account_id="a", post_id="1234567890123456789",
                identity_source="fixture")
    assert p.post_id == "1234567890123456789"


def test_utc():
    time = datetime(2026, 1, 1, 2, tzinfo=timezone(timedelta(hours=2)))
    assert Capture(run_id="x", captured_at=time).captured_at.hour == 0
    with pytest.raises(ValidationError):
        Capture(run_id="x", captured_at=datetime(2026, 1, 1))


def test_window_rules():
    now = datetime.now(timezone.utc)
    with pytest.raises(ValidationError):
        Window(aggregation=Aggregation.WINDOW, start=now, end=now)
    with pytest.raises(ValidationError):
        Window(aggregation=Aggregation.LIFETIME, start=now)


def test_zero_missing_and_scope_separation():
    p, c, w = fixtures()
    obs = p.fetch_metrics(p.account_id, p.post, ["REACTION", "OTHER"], w, c)
    assert obs[0].value == 0 and obs[0].availability == Availability.AVAILABLE
    assert obs[1].value is None and obs[1].availability == Availability.UNSUPPORTED
    account = p.fetch_metrics(p.account_id, None, ["REACTION"], w, c)[0]
    assert account.post is None and account.observation_id != obs[0].observation_id
    with pytest.raises(ValidationError):
        Observation.model_validate({**obs[0].model_dump(), "value": None})
    with pytest.raises(ValidationError):
        Observation.model_validate({**obs[1].model_dump(), "value": 0})
    with pytest.raises(ValidationError):
        Observation.model_validate({**obs[0].model_dump(), "account_id": "wrong"})


def test_idempotency_and_later_capture():
    p, c, w = fixtures()
    first = p.fetch_metrics(p.account_id, p.post, ["IMPRESSION"], w, c)[0]
    later_time = c.captured_at + timedelta(minutes=1)
    retry = p.fetch_metrics(p.account_id, p.post, ["IMPRESSION"], w,
                            Capture(run_id=c.run_id, captured_at=later_time))[0]
    later = p.fetch_metrics(p.account_id, p.post, ["IMPRESSION"], w,
                            Capture(run_id="run-b", captured_at=later_time))[0]
    assert first.observation_id == retry.observation_id
    assert first.observation_id != later.observation_id
    sink = FakeSink()
    for o in (first, retry, later):
        sink.upsert([OutboxItem(key=o.observation_id, observation=o)])
    assert len(sink.rows) == 2


def test_demographics_not_fabricated():
    p, c, _ = fixtures()
    with pytest.raises(UnsupportedCapability) as error:
        p.fetch_demographics(p.post, c)
    assert error.value.status == Availability.UNSUPPORTED


def test_cli(monkeypatch, capsys):
    for k in ("INSIGHT_LIVE", "INSIGHT_SINK_WRITE", "INSIGHT_PERSIST", "INSIGHT_MARKETING_VERSION"):
        monkeypatch.delenv(k, raising=False)
    assert main(["demo"]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["mode"] == "synthetic" and report["observations"] == 3
    monkeypatch.setenv("INSIGHT_LIVE", "true")
    assert main(["demo"]) == 2
