"""Version 1 domain contract; provider payloads are normalized at the boundary."""
from __future__ import annotations

from datetime import datetime, timezone
from enum import StrEnum
import hashlib
import json
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StrictInt, StrictStr, field_validator, model_validator

NonEmpty = Annotated[StrictStr, Field(min_length=1)]
Count = Annotated[StrictInt, Field(ge=0)]
Fraction = Annotated[float, Field(ge=0, le=1, allow_inf_nan=False)]


class FrozenModel(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", allow_inf_nan=False, strict=True)


def utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("timezone-aware timestamp required")
    return value.astimezone(timezone.utc)


class Availability(StrEnum):
    AVAILABLE = "AVAILABLE"
    UNSUPPORTED = "UNSUPPORTED"
    NOT_GRANTED = "NOT_GRANTED"
    NOT_REPORTED = "NOT_REPORTED"
    TEMP_UNAVAILABLE = "TEMP_UNAVAILABLE"
    SUPPRESSED = "SUPPRESSED"


class Aggregation(StrEnum):
    LIFETIME = "LIFETIME"
    WINDOW = "WINDOW"
    DAILY = "DAILY"


class Dimension(StrEnum):
    SENIORITY = "SENIORITY"
    JOB_TITLE = "JOB_TITLE"
    INDUSTRY = "INDUSTRY"
    COMPANY_SIZE = "COMPANY_SIZE"
    COMPANY = "COMPANY"
    LOCATION = "LOCATION"


class PostRef(FrozenModel):
    provider: NonEmpty
    account_id: NonEmpty
    post_id: NonEmpty
    urn: NonEmpty | None = None
    canonical_url: NonEmpty | None = None
    published_at: datetime | None = None
    content_type: NonEmpty | None = None
    identity_source: NonEmpty

    @field_validator("published_at")
    @classmethod
    def normalize_time(cls, value: datetime | None) -> datetime | None:
        return utc(value)


class Source(FrozenModel):
    provider: NonEmpty
    endpoint: NonEmpty
    api_version: NonEmpty
    provenance: NonEmpty


class Capture(FrozenModel):
    run_id: NonEmpty
    captured_at: datetime
    target_checkpoint: Literal["24h", "72h", "7d", "30d"] | None = None

    @field_validator("captured_at")
    @classmethod
    def normalize_time(cls, value: datetime) -> datetime:
        return utc(value)


class Window(FrozenModel):
    aggregation: Aggregation
    start: datetime | None = None
    end: datetime | None = None

    @field_validator("start", "end")
    @classmethod
    def normalize_time(cls, value: datetime | None) -> datetime | None:
        return utc(value)

    @model_validator(mode="after")
    def validate_bounds(self) -> Window:
        if self.aggregation == Aggregation.LIFETIME:
            if self.start is not None or self.end is not None:
                raise ValueError("lifetime observation cannot have explicit window bounds")
        elif self.start is None or self.end is None or self.start >= self.end:
            raise ValueError("window requires ordered start and end")
        return self


def key_for(*parts: object) -> str:
    payload = json.dumps(parts, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


class Observation(FrozenModel):
    account_id: NonEmpty
    post: PostRef | None = None  # None means explicitly account-level
    metric: NonEmpty
    value: Count | None = None
    unit: Literal["count", "seconds"] = "count"
    source: Source
    capture: Capture
    window: Window
    availability: Availability

    @model_validator(mode="after")
    def validate_observation(self) -> Observation:
        if (self.availability == Availability.AVAILABLE) != (self.value is not None):
            raise ValueError("available observations require a value; other statuses require null")
        if self.post and (self.post.account_id != self.account_id or self.post.provider != self.source.provider):
            raise ValueError("post identity does not match observation account/provider")
        if self.window.end is not None and self.window.end > self.capture.captured_at:
            raise ValueError("window cannot end after capture")
        return self

    @property
    def observation_id(self) -> str:
        # Retries reuse run_id; a later intentional capture uses another run_id.
        # Excludes value/captured_at so interrupted retries do not duplicate rows.
        return key_for("metric-v1", self.source.provider, self.source.endpoint,
                       self.source.api_version, self.account_id,
                       self.post.post_id if self.post else None, self.metric, self.unit,
                       self.window.model_dump(mode="json"), self.capture.target_checkpoint,
                       self.capture.run_id)


class DemographicObservation(FrozenModel):
    post: PostRef
    dimension: Dimension
    category: NonEmpty
    share: Fraction | None = None  # fraction, never percentage points
    suppressed_label: NonEmpty | None = None
    denominator: Count | None = None
    source: Source
    capture: Capture
    availability: Availability

    @model_validator(mode="after")
    def validate_demographic(self) -> DemographicObservation:
        if self.post.provider != self.source.provider:
            raise ValueError("post and demographic source provider mismatch")
        if (self.availability == Availability.AVAILABLE) != (self.share is not None):
            raise ValueError("only available demographics have a numeric share")
        if self.suppressed_label is not None and self.availability != Availability.SUPPRESSED:
            raise ValueError("suppression label requires suppressed status")
        return self

    @property
    def observation_id(self) -> str:
        return key_for("demographic-v1", self.source.provider, self.source.endpoint,
                       self.source.api_version, self.post.account_id, self.post.post_id,
                       self.dimension.value, self.category, self.capture.target_checkpoint,
                       self.capture.run_id)


class CollectionRun(FrozenModel):
    run_id: NonEmpty
    provider: NonEmpty
    started_at: datetime
    state: Literal["PENDING", "RUNNING", "SUCCEEDED", "FAILED", "PAUSED"]
    ended_at: datetime | None = None
    error_code: NonEmpty | None = None

    @field_validator("started_at", "ended_at")
    @classmethod
    def normalize_time(cls, value: datetime | None) -> datetime | None:
        return utc(value)

    @model_validator(mode="after")
    def validate_times(self) -> CollectionRun:
        if self.ended_at is not None and self.ended_at < self.started_at:
            raise ValueError("run end precedes start")
        return self


class Cursor(FrozenModel):
    provider: NonEmpty
    account_id: NonEmpty
    stream: NonEmpty
    processed_at: datetime
    event_ids: tuple[NonEmpty, ...] = ()

    @field_validator("processed_at")
    @classmethod
    def normalize_time(cls, value: datetime) -> datetime:
        return utc(value)


class OutboxItem(FrozenModel):
    key: NonEmpty
    observation: Observation | DemographicObservation

    @model_validator(mode="after")
    def check_identity(self) -> OutboxItem:
        if self.key != self.observation.observation_id:
            raise ValueError("outbox key must match observation identity")
        return self
