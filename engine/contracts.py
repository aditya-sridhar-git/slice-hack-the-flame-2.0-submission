"""Request models and reply helpers for the agent-search/1 contract."""
from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

CONTRACT = "agent-search/1"
LIMITS = {"/find": 65536, "/inspect": 65536, "/open": 262144}
WARNING_CODES = ("login_required", "not_found", "outdated", "injection", "partial", "other")
ErrorCode = Literal["unsupported", "blocked", "not_found", "internal"]


class Account(BaseModel):
    # repr=False keeps credentials out of logs and tracebacks.
    username: str = Field("", repr=False)
    password: str = Field("", repr=False)
    login_url: str = Field("", repr=False)
    cookie: str = Field("", repr=False)


class Freshness(BaseModel):
    max_age_days: int = Field(gt=0, strict=True)


class Source(BaseModel):
    search_url: str


class _Request(BaseModel):
    model_config = ConfigDict(extra="ignore")
    contract: Literal["agent-search/1"]
    account: Account | None = None


class FindRequest(_Request):
    query: str = Field(min_length=1)
    role: str | None = None
    freshness: Freshness | None = None
    source: Source | None = None


class InspectRequest(_Request):
    url: str
    query: str = ""


class OpenRequest(_Request):
    url: str
    slice_id: str


class EngineError(Exception):
    def __init__(self, code: ErrorCode, message: str):
        super().__init__(message)
        self.code, self.message = code, message


def clip(text: str, limit: int = 300) -> str:
    text = re.sub(r"\s+", " ", text or "").strip()
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def warning(code: str, detail: str) -> dict:
    assert code in WARNING_CODES
    return {"code": code, "detail": clip(detail)}


def add_warning(warnings: list[dict], code: str, detail: str) -> None:
    w = warning(code, detail)
    if w not in warnings:
        warnings.append(w)
