from datetime import datetime, timedelta, timezone
import sqlite3

import pytest

from linkedin_insight.domain.fakes import FakeProvider, FakeSink
from linkedin_insight.domain.models import Aggregation, Capture, CollectionRun, Cursor, Window
from linkedin_insight.storage.sqlite import SQLiteRepository

NOW = datetime(2026, 1, 1, tzinfo=timezone.utc)


def fixtures(run_id="run-a", time=NOW):
    provider = FakeProvider()
    run = CollectionRun(run_id=run_id, provider="fake", started_at=time, state="SUCCEEDED", ended_at=time)
    capture = Capture(run_id=run_id, captured_at=time)
    observations = provider.fetch_metrics(provider.account_id, provider.post,
        ["IMPRESSION", "REACTION", "MEMBERS_REACHED"], Window(aggregation=Aggregation.LIFETIME), capture)
    cursor = Cursor(provider="fake", account_id=provider.account_id, stream="synthetic", processed_at=time)
    return run, provider.post, observations, cursor


def test_replay_restart_and_ack(tmp_path):
    path = tmp_path / "synthetic.db"
    run, post, obs, cursor = fixtures()
    with SQLiteRepository(path) as repo:
        repo.commit_batch(run, [post], obs, cursor)
        repo.commit_batch(run, [post], obs, cursor)
        assert repo.count_observations() == 3
        assert len(repo.pending()) == 3
    with SQLiteRepository(path) as repo:
        assert repo.get_cursor("fake", post.account_id, "synthetic") == cursor
        items = repo.pending()
        assert {o.observation.metric: o.observation.value for o in items} == {
            "IMPRESSION": 120, "REACTION": 0, "MEMBERS_REACHED": None}
        sink = FakeSink()
        repo.acknowledge(list(sink.upsert(items)))
        repo.commit_batch(run, [post], obs, cursor)
        assert repo.count_observations() == 3
        assert repo.pending() == ()


def test_cursor_rollback_atomic():
    with SQLiteRepository() as repo:
        run, post, obs, cursor = fixtures()
        repo.commit_batch(run, [post], obs, cursor)
        next_run, _, later, _ = fixtures("run-b", NOW + timedelta(hours=1))
        older = cursor.model_copy(update={"processed_at": NOW - timedelta(seconds=1)})
        with pytest.raises(ValueError):
            repo.commit_batch(next_run, [post], later, older)
        assert repo.count_observations() == 3
        assert repo.get_cursor("fake", post.account_id, "synthetic") == cursor


def test_same_timestamp_cursor_unions_events():
    with SQLiteRepository() as repo:
        run, post, obs, cursor = fixtures()
        repo.commit_batch(run, [post], obs, cursor.model_copy(update={"event_ids": ("a",)}))
        repo.commit_batch(run, [post], obs, cursor.model_copy(update={"event_ids": ("b",)}))
        assert repo.get_cursor("fake", post.account_id, "synthetic").event_ids == ("a", "b")


def test_foreign_key_failure_rolls_back():
    with SQLiteRepository() as repo:
        run, post, obs, cursor = fixtures()
        with pytest.raises(sqlite3.IntegrityError):
            repo.commit_batch(run, [], obs, cursor)
        assert repo.count_observations() == 0
        assert repo.get_cursor("fake", post.account_id, "synthetic") is None


def test_no_live_data():
    with SQLiteRepository() as repo:
        run, post, obs, cursor = fixtures()
        with pytest.raises(PermissionError):
            repo.commit_batch(run.model_copy(update={"provider": "linkedin"}), [post], obs, cursor)
        assert repo.count_observations() == 0


def test_retention_and_delete_cascade():
    with SQLiteRepository() as repo:
        run, post, obs, cursor = fixtures()
        repo.commit_batch(run, [post], obs, cursor)
        run2, _, obs2, cursor2 = fixtures("run-b", NOW + timedelta(hours=1))
        repo.commit_batch(run2, [post], obs2, cursor2)
        assert repo.purge_before(NOW + timedelta(minutes=30)) == 3
        assert len(repo.pending()) == 3
        assert repo.delete_account("fake", post.account_id) == 3
        assert repo.count_observations() == 0
        assert repo.pending() == ()
        assert repo.get_cursor("fake", post.account_id, "synthetic") is None
