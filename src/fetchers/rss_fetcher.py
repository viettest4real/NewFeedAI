"""RSS and Atom feed fetcher (HN, Reddit, 80.lv, GameDeveloper, MIT Tech Review, etc.)."""

from __future__ import annotations

import logging
import re
from typing import Any

import feedparser

from src.fetchers.base import BaseFetcher
from src.models import CategoryType, RawItem

logger = logging.getLogger(__name__)

_HN_POINTS_RE = re.compile(r"Points:\s*(\d+)", re.IGNORECASE)


class RSSFetcher(BaseFetcher):
    """Fetch and parse standard RSS/Atom feeds with custom User-Agent support."""

    def fetch(self, source_cfg: dict[str, Any], category: CategoryType) -> list[RawItem]:
        source_name = str(source_cfg.get("name", "RSS Feed"))
        url = str(source_cfg.get("url", "")).strip()
        if not url or "<YOUR_" in url:
            logger.info("Skipping unconfigured RSS placeholder '%s'.", source_name)
            return []

        user_agent = source_cfg.get("user_agent")
        min_score = int(source_cfg.get("min_score", 0) or 0)
        max_items = int(source_cfg.get("max_items", 15) or 15)
        keywords_any = [str(k).lower() for k in source_cfg.get("keywords_any", []) if str(k).strip()]

        with self.create_client(user_agent=user_agent) as client:
            response = client.get(url)
            response.raise_for_status()

        parsed = feedparser.parse(response.content)
        if getattr(parsed, "bozo", False) and not getattr(parsed, "entries", None):
            raise ValueError(f"Malformed feed response from {url}: {parsed.bozo_exception}")

        items: list[RawItem] = []
        for entry in parsed.entries:
            title = self.clean_html_text(entry.get("title", ""))
            link = str(entry.get("link", "")).strip()
            if not title or not link:
                continue

            raw_summary = entry.get("summary") or entry.get("description") or ""
            if not raw_summary and entry.get("content"):
                content_list = entry.get("content")
                if isinstance(content_list, list) and content_list:
                    raw_summary = content_list[0].get("value", "")

            summary = self.clean_html_text(raw_summary)
            score = self._extract_score(entry, raw_summary)

            if min_score > 0 and score < min_score:
                continue

            if keywords_any:
                haystack = f"{title} {summary}".lower()
                if not any(kw in haystack for kw in keywords_any):
                    continue

            published_at = self.parse_datetime(
                entry.get("published_parsed") or entry.get("updated_parsed")
            )

            items.append(
                RawItem(
                    title=title,
                    url=link,
                    source=source_name,
                    category_hint=category,
                    summary=summary,
                    score=score,
                    min_score=min_score,
                    published_at=published_at,
                )
            )
            if len(items) >= max_items:
                break

        return items

    @staticmethod
    def _extract_score(entry: Any, raw_summary: str) -> int:
        """Extract points/score when provided by feeds such as hnrss."""
        points_match = _HN_POINTS_RE.search(str(raw_summary or ""))
        if points_match:
            return int(points_match.group(1))
        raw_score = entry.get("score")
        if raw_score is not None:
            try:
                return int(raw_score)
            except (TypeError, ValueError):
                return 0
        return 0
