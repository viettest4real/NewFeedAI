"""Hugging Face Daily Papers JSON API fetcher."""

from __future__ import annotations

from typing import Any

from src.fetchers.base import BaseFetcher
from src.models import CategoryType, RawItem


class HuggingFaceFetcher(BaseFetcher):
    """Fetch trending daily AI papers from the Hugging Face public JSON API."""

    DEFAULT_URL = "https://huggingface.co/api/daily_papers"

    def fetch(self, source_cfg: dict[str, Any], category: CategoryType) -> list[RawItem]:
        source_name = str(source_cfg.get("name", "Hugging Face Daily Papers"))
        url = str(source_cfg.get("url", self.DEFAULT_URL)).strip()
        min_score = int(source_cfg.get("min_score", 0) or 0)
        max_items = int(source_cfg.get("max_items", 12) or 12)

        with self.create_client() as client:
            response = client.get(url)
            response.raise_for_status()
            payload = response.json()

        if not isinstance(payload, list):
            raise ValueError("Expected list response from Hugging Face Daily Papers API.")

        items: list[RawItem] = []
        for entry in payload:
            if not isinstance(entry, dict):
                continue
            paper = entry.get("paper") if isinstance(entry.get("paper"), dict) else entry
            paper_id = str(paper.get("id", "")).strip()
            title = str(entry.get("title") or paper.get("title") or "").strip()
            if not paper_id or not title:
                continue

            upvotes = int(paper.get("upvotes", entry.get("upvotes", 0)) or 0)
            if min_score > 0 and upvotes < min_score:
                continue

            summary = str(entry.get("summary") or paper.get("summary") or "").strip()
            published_at = self.parse_datetime(entry.get("publishedAt") or paper.get("publishedAt"))
            paper_url = f"https://huggingface.co/papers/{paper_id}"

            items.append(
                RawItem(
                    title=f"{title} ({upvotes} upvotes)" if upvotes else title,
                    url=paper_url,
                    source=source_name,
                    category_hint=category,
                    summary=summary,
                    score=upvotes,
                    min_score=min_score,
                    published_at=published_at,
                )
            )

        items.sort(key=lambda item: item.score, reverse=True)
        return items[:max_items]
