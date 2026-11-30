"""Zero-token pre-filtering, URL deduplication, freshness check, and text truncation."""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import Optional

from src.models import CategoryType, RawItem
from src.storage import SeenStorage, normalize_url

CATEGORY_ORDER: tuple[CategoryType, ...] = (
    "game_job_hanoi",
    "ai_news",
    "tech_breakthrough",
)


def truncate_summary(text: str, max_chars: int = 200) -> str:
    """Collapse whitespace and truncate summary cleanly within max_chars."""
    cleaned = " ".join(str(text or "").split()).strip()
    if max_chars <= 0 or len(cleaned) <= max_chars:
        return cleaned
    if max_chars <= 3:
        return cleaned[:max_chars]
    return cleaned[: max_chars - 3].rstrip() + "..."


def _item_sort_key(item: RawItem) -> tuple[int, float]:
    ts = item.published_at.timestamp() if item.published_at else 0.0
    return (item.score, ts)


def select_balanced_items(items: list[RawItem], limit: int) -> list[RawItem]:
    """Select up to `limit` top-scoring items while balancing across categories."""
    if limit <= 0 or len(items) <= limit:
        return list(items)

    buckets: dict[CategoryType, list[RawItem]] = defaultdict(list)
    for item in items:
        buckets[item.category_hint].append(item)

    for cat in buckets:
        buckets[cat].sort(key=_item_sort_key, reverse=True)

    selected: list[RawItem] = []
    indices: dict[CategoryType, int] = {cat: 0 for cat in CATEGORY_ORDER}

    while len(selected) < limit:
        progressed = False
        for cat in CATEGORY_ORDER:
            bucket = buckets.get(cat, [])
            idx = indices[cat]
            if idx < len(bucket):
                selected.append(bucket[idx])
                indices[cat] = idx + 1
                progressed = True
                if len(selected) >= limit:
                    break
        if not progressed:
            break

    return selected


def prefilter_items(
    items: list[RawItem],
    storage: SeenStorage,
    max_age_hours: int = 36,
    summary_max_chars: int = 200,
    max_items: int = 0,
    now: Optional[datetime] = None,
) -> list[RawItem]:
    """Filter out seen, stale, under-threshold, and duplicate items without spending tokens."""
    current = now or datetime.now(timezone.utc)
    if current.tzinfo is None:
        current = current.replace(tzinfo=timezone.utc)
    age_cutoff = current - timedelta(hours=max(1, int(max_age_hours)))

    seen_in_batch: set[str] = set()
    filtered: list[RawItem] = []

    for item in items:
        normalized = normalize_url(item.url)
        if not item.title or not normalized:
            continue
        if normalized in seen_in_batch or storage.is_seen(normalized):
            continue
        if item.min_score > 0 and item.score < item.min_score:
            continue
        if item.published_at is not None:
            pub_dt = (
                item.published_at.replace(tzinfo=timezone.utc)
                if item.published_at.tzinfo is None
                else item.published_at.astimezone(timezone.utc)
            )
            if pub_dt < age_cutoff:
                continue

        seen_in_batch.add(normalized)
        filtered.append(
            item.model_copy(
                update={
                    "summary": truncate_summary(item.summary, max_chars=summary_max_chars),
                }
            )
        )

    if max_items > 0 and len(filtered) > max_items:
        filtered = select_balanced_items(filtered, max_items)

    return filtered


def build_llm_payload(items: list[RawItem], summary_max_chars: int = 200) -> list[dict[str, str]]:
    """Build compact token-optimized JSON records for the LLM."""
    return [
        {
            "title": item.title,
            "source": item.source,
            "category_hint": item.category_hint,
            "url": item.url,
            "summary": truncate_summary(item.summary, max_chars=summary_max_chars),
        }
        for item in items
    ]
