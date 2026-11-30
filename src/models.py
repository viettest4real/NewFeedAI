"""Pydantic schemas for fetched raw items and AI-summarized digest items."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Literal, Optional

from pydantic import BaseModel, Field, field_validator

CategoryType = Literal["game_job_hanoi", "ai_news", "tech_breakthrough"]
PriorityType = Literal["urgent", "high", "normal"]


class RawItem(BaseModel):
    """Normalized item emitted by any source fetcher prior to AI processing."""

    title: str
    url: str
    source: str
    category_hint: CategoryType
    summary: str = ""
    score: int = 0
    min_score: int = 0
    published_at: Optional[datetime] = None

    @field_validator("title", "url", "source", mode="before")
    @classmethod
    def _strip_text(cls, value: Any) -> str:
        if value is None:
            return ""
        return str(value).strip()

    @field_validator("summary", mode="before")
    @classmethod
    def _normalize_summary(cls, value: Any) -> str:
        if value is None:
            return ""
        return " ".join(str(value).split())

    @field_validator("published_at", mode="before")
    @classmethod
    def _ensure_utc_datetime(cls, value: Any) -> Optional[datetime]:
        if value is None or value == "":
            return None
        if isinstance(value, datetime):
            if value.tzinfo is None:
                return value.replace(tzinfo=timezone.utc)
            return value.astimezone(timezone.utc)
        if isinstance(value, str):
            raw = value.strip()
            if raw.endswith("Z"):
                raw = raw[:-1] + "+00:00"
            parsed = datetime.fromisoformat(raw)
            if parsed.tzinfo is None:
                return parsed.replace(tzinfo=timezone.utc)
            return parsed.astimezone(timezone.utc)
        return None


class DigestItem(BaseModel):
    """Structured Vietnamese digest item returned by the LLM."""

    category: CategoryType
    priority: PriorityType = "normal"
    title: str
    bullets: list[str] = Field(default_factory=list)
    action_hint: Optional[str] = None
    url: str

    @field_validator("title", "url", mode="before")
    @classmethod
    def _strip_required_strings(cls, value: Any) -> str:
        if value is None:
            return ""
        return str(value).strip()

    @field_validator("bullets", mode="before")
    @classmethod
    def _clean_bullets(cls, value: Any) -> list[str]:
        if not value:
            return []
        if isinstance(value, str):
            items = [value]
        else:
            items = list(value)
        cleaned: list[str] = []
        for item in items:
            text = " ".join(str(item or "").split()).strip()
            if text:
                cleaned.append(text)
            if len(cleaned) >= 2:
                break
        return cleaned

    @field_validator("action_hint", mode="before")
    @classmethod
    def _normalize_action_hint(cls, value: Any) -> Optional[str]:
        if value is None:
            return None
        text = " ".join(str(value).split()).strip()
        if not text or text.lower() in {"null", "none", "n/a", "na", "-"}:
            return None
        return text


class DigestResponse(BaseModel):
    """Top-level structured output returned by the LLM processor."""

    digest_title: str = "Radar 12h"
    items: list[DigestItem] = Field(default_factory=list)

    @field_validator("digest_title", mode="before")
    @classmethod
    def _normalize_title(cls, value: Any) -> str:
        text = " ".join(str(value or "").split()).strip()
        return text or "Radar 12h"
