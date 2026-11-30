"""Abstract base class and shared helpers for all data source fetchers."""

from __future__ import annotations

import logging
import time
from abc import ABC, abstractmethod
from datetime import datetime, timezone
from typing import Any, Optional

import httpx
from bs4 import BeautifulSoup

from src.models import CategoryType, RawItem

logger = logging.getLogger(__name__)

DEFAULT_USER_AGENT = "daily-radar/1.0 (+https://github.com/daily-radar)"


class BaseFetcher(ABC):
    """Base contract for modular, fault-tolerant source fetchers."""

    def __init__(self, timeout: float = 15.0) -> None:
        self.timeout = float(timeout)

    def build_headers(self, user_agent: Optional[str] = None) -> dict[str, str]:
        """Return standard HTTP request headers with an optional custom User-Agent."""
        return {
            "User-Agent": user_agent or DEFAULT_USER_AGENT,
            "Accept": "application/json, application/xml, text/xml, text/html;q=0.9, */*;q=0.8",
            "Accept-Language": "en-US,en;q=0.9,vi;q=0.8",
        }

    def create_client(self, user_agent: Optional[str] = None) -> httpx.Client:
        """Create a pre-configured httpx Client with timeouts and redirect support."""
        return httpx.Client(
            timeout=self.timeout,
            follow_redirects=True,
            headers=self.build_headers(user_agent=user_agent),
        )

    @staticmethod
    def clean_html_text(raw_html: str) -> str:
        """Strip HTML tags and collapse whitespace into clean plain text."""
        if not raw_html:
            return ""
        soup = BeautifulSoup(str(raw_html), "html.parser")
        for tag in soup(["script", "style", "noscript"]):
            tag.decompose()
        return " ".join(soup.get_text(" ", strip=True).split())

    @staticmethod
    def parse_datetime(value: Any) -> Optional[datetime]:
        """Parse feedparser struct_time or ISO-8601 strings into UTC datetimes."""
        if value is None or value == "":
            return None
        if isinstance(value, datetime):
            return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)
        if isinstance(value, time.struct_time):
            return datetime(*value[:6], tzinfo=timezone.utc)
        if isinstance(value, str):
            raw = value.strip()
            if raw.endswith("Z"):
                raw = raw[:-1] + "+00:00"
            try:
                parsed = datetime.fromisoformat(raw)
                return parsed.replace(tzinfo=timezone.utc) if parsed.tzinfo is None else parsed.astimezone(timezone.utc)
            except ValueError:
                return None
        return None

    @abstractmethod
    def fetch(self, source_cfg: dict[str, Any], category: CategoryType) -> list[RawItem]:
        """Fetch raw items for a single configured source."""

    def safe_fetch(self, source_cfg: dict[str, Any], category: CategoryType) -> list[RawItem]:
        """Run fetch with error isolation so one failing source never stops the run."""
        source_name = str(source_cfg.get("name", source_cfg.get("type", "unknown")))
        try:
            items = self.fetch(source_cfg, category)
            logger.info("Fetched %d items from '%s'.", len(items), source_name)
            return items
        except Exception as exc:
            logger.warning("Source '%s' failed (%s) - skipping.", source_name, exc)
            return []
