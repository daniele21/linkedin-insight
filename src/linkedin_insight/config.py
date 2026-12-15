"""Fail-closed configuration. No secrets are represented by this model."""
from __future__ import annotations

import os
from collections.abc import Mapping
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class Settings(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    live: bool = False
    sink_write: bool = False
    persist: bool = False
    dma_version: Literal["202312"] = "202312"
    marketing_version: str | None = Field(default=None, pattern=r"^20[0-9]{2}(0[1-9]|1[0-2])$")

    @model_validator(mode="after")
    def check_gates(self) -> Settings:
        # Foundation has no consent or data-use policy implementation yet.
        if self.live or self.sink_write or self.persist:
            raise ValueError("Real access and persistence are disabled until authorization and data-use gates are implemented")
        return self

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> Settings:
        e = os.environ if env is None else env

        def flag(name: str) -> bool:
            value = e.get(name, "false").strip().lower()
            if value not in {"true", "false"}:
                raise ValueError(f"{name} must be true or false")
            return value == "true"

        return cls(live=flag("INSIGHT_LIVE"), sink_write=flag("INSIGHT_SINK_WRITE"),
                   persist=flag("INSIGHT_PERSIST"),
                   marketing_version=e.get("INSIGHT_MARKETING_VERSION") or None)
