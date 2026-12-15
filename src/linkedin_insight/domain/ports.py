"""Provider/repository/sink protocols; implementation can proceed independently."""
from __future__ import annotations

from collections.abc import Sequence
from typing import Protocol

from .models import (
    Availability, Capture, CollectionRun, Cursor, DemographicObservation,
    Observation, OutboxItem, PostRef, Window,
)


class UnsupportedCapability(RuntimeError):
    def __init__(self, status: Availability):
        self.status = status
        super().__init__(status.value)


class Provider(Protocol):
    def capabilities(self) -> dict[str, Availability]: ...
    def discover_posts(self) -> Sequence[PostRef]: ...
    def fetch_metrics(self, account_id: str, post: PostRef | None,
                      metrics: Sequence[str], window: Window,
                      capture: Capture) -> Sequence[Observation]: ...
    def fetch_demographics(self, post: PostRef,
                           capture: Capture) -> Sequence[DemographicObservation]: ...
    def poll_changes(self, cursor: Cursor) -> tuple[Sequence[PostRef], Cursor]: ...


class Repository(Protocol):
    def commit_batch(self, run: CollectionRun, posts: Sequence[PostRef],
                     observations: Sequence[Observation | DemographicObservation],
                     cursor: Cursor | None = None) -> None: ...
    def pending(self, limit: int = 100) -> Sequence[OutboxItem]: ...
    def acknowledge(self, keys: Sequence[str]) -> None: ...


class Sink(Protocol):
    def upsert(self, items: Sequence[OutboxItem]) -> set[str]: ...


class TokenSource(Protocol):
    def access_token(self, required_scope: str) -> str: ...
