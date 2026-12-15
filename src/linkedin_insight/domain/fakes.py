"""Synthetic-only test adapters. Never connected to a live account."""
from __future__ import annotations

from collections.abc import Sequence

from .models import Availability, Capture, Cursor, Observation, OutboxItem, PostRef, Source, Window
from .ports import UnsupportedCapability


class FakeProvider:
    account_id = "synthetic-account"
    post = PostRef(provider="fake", account_id=account_id, post_id="synthetic-post",
                   identity_source="fixture")

    def capabilities(self) -> dict[str, Availability]:
        return {"discover_posts": Availability.AVAILABLE,
                "fetch_metrics": Availability.AVAILABLE,
                "fetch_demographics": Availability.UNSUPPORTED,
                "poll_changes": Availability.UNSUPPORTED}

    def discover_posts(self) -> Sequence[PostRef]:
        return (self.post,)

    def fetch_metrics(self, account_id: str, post: PostRef | None, metrics: Sequence[str],
                      window: Window, capture: Capture) -> Sequence[Observation]:
        if account_id != self.account_id or (post is not None and post != self.post):
            raise ValueError("fake provider accepts synthetic fixtures only")
        data = {"IMPRESSION": 120, "REACTION": 0}
        source = Source(provider="fake", endpoint="synthetic", api_version="1",
                        provenance="synthetic fixture")
        return tuple(Observation(account_id=account_id, post=post, metric=metric,
                                 value=data.get(metric), source=source, window=window,
                                 capture=capture,
                                 availability=Availability.AVAILABLE if metric in data else Availability.UNSUPPORTED)
                     for metric in metrics)

    def fetch_demographics(self, post: PostRef, capture: Capture):
        raise UnsupportedCapability(Availability.UNSUPPORTED)

    def poll_changes(self, cursor: Cursor):
        raise UnsupportedCapability(Availability.UNSUPPORTED)


class FakeSink:
    def __init__(self) -> None:
        self.rows: dict[str, OutboxItem] = {}

    def upsert(self, items: Sequence[OutboxItem]) -> set[str]:
        for item in items:
            self.rows.setdefault(item.key, item)
        return {item.key for item in items}
