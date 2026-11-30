"""Declarative registry mapping config source types to BaseFetcher implementations."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

import yaml

from src.fetchers.base import BaseFetcher
from src.fetchers.github_fetcher import GitHubSearchFetcher, GitHubTrendingFetcher
from src.fetchers.hf_fetcher import HuggingFaceFetcher
from src.fetchers.job_fetcher import (
    GmailImapJobFetcher,
    LinkedInJobsFetcher,
    TopDevJobsFetcher,
)
from src.fetchers.rss_fetcher import RSSFetcher
from src.models import CategoryType, RawItem

logger = logging.getLogger(__name__)

FETCHER_CLASSES: dict[str, type[BaseFetcher]] = {
    "rss": RSSFetcher,
    "github_trending": GitHubTrendingFetcher,
    "github_search": GitHubSearchFetcher,
    "hf_daily_papers": HuggingFaceFetcher,
    "linkedin_jobs": LinkedInJobsFetcher,
    "topdev_jobs": TopDevJobsFetcher,
    "gmail_imap": GmailImapJobFetcher,
}

VALID_CATEGORIES: tuple[CategoryType, ...] = (
    "game_job_hanoi",
    "ai_news",
    "tech_breakthrough",
)


def get_fetcher(source_type: str, timeout: float = 15.0) -> BaseFetcher:
    """Instantiate the appropriate fetcher for a declared source type."""
    cls = FETCHER_CLASSES.get(source_type)
    if cls is None:
        raise KeyError(f"Unsupported source type: {source_type}")
    return cls(timeout=timeout)


def load_sources_config(config_path: Path | str) -> dict[str, Any]:
    """Load YAML source configuration safely using UTF-8."""
    path = Path(config_path)
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"Invalid YAML root in {path}")
    return data


def fetch_all_sources(config_path: Path | str) -> tuple[list[RawItem], dict[str, Any]]:
    """Fetch all enabled sources declared in config/sources.yaml with isolation."""
    config = load_sources_config(config_path)
    settings = config.get("settings") or {}
    timeout = float(settings.get("request_timeout_sec", 15) or 15)

    categories = config.get("categories") or {}
    all_items: list[RawItem] = []

    for category_key in VALID_CATEGORIES:
        category_cfg = categories.get(category_key) or {}
        sources = category_cfg.get("sources") or []
        for source_cfg in sources:
            if not isinstance(source_cfg, dict):
                continue
            if not source_cfg.get("enabled", True):
                logger.debug("Skipping disabled source: %s", source_cfg.get("name", "unnamed"))
                continue

            source_type = str(source_cfg.get("type", "")).strip()
            try:
                fetcher = get_fetcher(source_type, timeout=timeout)
            except KeyError as exc:
                logger.warning("Skipping source '%s': %s", source_cfg.get("name", "?"), exc)
                continue

            fetched = fetcher.safe_fetch(source_cfg, category_key)
            all_items.extend(fetched)

    return all_items, settings
