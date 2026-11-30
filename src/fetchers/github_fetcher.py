"""GitHub fetchers: daily Trending page scraper and GitHub Search API."""

from __future__ import annotations

import os
import re
from datetime import datetime, timedelta, timezone
from typing import Any

from bs4 import BeautifulSoup

from src.fetchers.base import BaseFetcher
from src.models import CategoryType, RawItem

_STARS_TODAY_RE = re.compile(r"([\d,]+)\s+stars?\s+today", re.IGNORECASE)
_DIGITS_RE = re.compile(r"([\d,]+)")


class GitHubTrendingFetcher(BaseFetcher):
    """Scrape rising repositories from github.com/trending."""

    def fetch(self, source_cfg: dict[str, Any], category: CategoryType) -> list[RawItem]:
        source_name = str(source_cfg.get("name", "GitHub Trending"))
        url = str(source_cfg.get("url", "https://github.com/trending?since=daily")).strip()
        min_score = int(source_cfg.get("min_score", 0) or 0)
        max_items = int(source_cfg.get("max_items", 12) or 12)

        with self.create_client() as client:
            response = client.get(url)
            response.raise_for_status()

        soup = BeautifulSoup(response.text, "html.parser")
        rows = soup.select("article.Box-row")
        if not rows:
            raise ValueError("No repository rows found in GitHub Trending HTML.")

        items: list[RawItem] = []
        now = datetime.now(timezone.utc)
        for row in rows:
            link_tag = row.select_one("h2 a[href]")
            if not link_tag:
                continue
            href = str(link_tag.get("href", "")).strip()
            if not href:
                continue
            repo_name = " ".join(link_tag.get_text(" ", strip=True).split()).replace(" / ", "/")
            repo_url = f"https://github.com{href}" if href.startswith("/") else href

            desc_tag = row.select_one("p")
            desc = self.clean_html_text(desc_tag.get_text(" ", strip=True)) if desc_tag else ""

            lang_tag = row.select_one('[itemprop="programmingLanguage"]')
            lang = lang_tag.get_text(" ", strip=True) if lang_tag else ""

            row_text = row.get_text(" ", strip=True)
            score = self._parse_stars_today(row_text)
            if score == 0:
                star_link = row.select_one('a[href$="/stargazers"]')
                if star_link:
                    match = _DIGITS_RE.search(star_link.get_text(" ", strip=True))
                    if match:
                        score = int(match.group(1).replace(",", ""))

            if min_score > 0 and score < min_score:
                continue

            prefix = f"[{lang}] " if lang else ""
            summary = f"{prefix}{desc}".strip()

            items.append(
                RawItem(
                    title=f"{repo_name} (+{score} stars today)" if score else repo_name,
                    url=repo_url,
                    source=source_name,
                    category_hint=category,
                    summary=summary,
                    score=score,
                    min_score=min_score,
                    published_at=now,
                )
            )
            if len(items) >= max_items:
                break

        return items

    @staticmethod
    def _parse_stars_today(text: str) -> int:
        match = _STARS_TODAY_RE.search(text or "")
        if not match:
            return 0
        return int(match.group(1).replace(",", ""))


class GitHubSearchFetcher(BaseFetcher):
    """Query GitHub Search API for active repositories across configured topics."""

    API_URL = "https://api.github.com/search/repositories"

    def fetch(self, source_cfg: dict[str, Any], category: CategoryType) -> list[RawItem]:
        source_name = str(source_cfg.get("name", "GitHub Search"))
        topics = [str(t).strip() for t in source_cfg.get("topics", ["ai-agents", "unity", "mcp"]) if str(t).strip()]
        min_stars = int(source_cfg.get("min_stars", 15) or 15)
        pushed_days = int(source_cfg.get("pushed_within_days", 7) or 7)
        max_per_topic = int(source_cfg.get("max_items_per_topic", 5) or 5)

        since_date = (datetime.now(timezone.utc) - timedelta(days=pushed_days)).strftime("%Y-%m-%d")
        headers = self.build_headers()
        headers["Accept"] = "application/vnd.github+json"
        github_token = os.getenv("GITHUB_TOKEN", "").strip()
        if github_token:
            headers["Authorization"] = f"Bearer {github_token}"

        seen_urls: set[str] = set()
        items: list[RawItem] = []

        with self.create_client() as client:
            client.headers.update(headers)
            for topic in topics:
                query = f"topic:{topic} pushed:>={since_date} stars:>={min_stars}"
                response = client.get(
                    self.API_URL,
                    params={
                        "q": query,
                        "sort": "stars",
                        "order": "desc",
                        "per_page": max_per_topic,
                    },
                )
                response.raise_for_status()
                payload = response.json()
                for repo in payload.get("items", []):
                    html_url = str(repo.get("html_url", "")).strip()
                    full_name = str(repo.get("full_name", "")).strip()
                    if not html_url or not full_name or html_url in seen_urls:
                        continue
                    seen_urls.add(html_url)

                    stars = int(repo.get("stargazers_count", 0) or 0)
                    language = str(repo.get("language") or "").strip()
                    description = str(repo.get("description") or "").strip()
                    lang_prefix = f"[{language}] " if language else ""
                    summary = f"Topic: {topic}. {lang_prefix}{description}".strip()
                    published_at = self.parse_datetime(repo.get("pushed_at") or repo.get("updated_at"))

                    items.append(
                        RawItem(
                            title=f"{full_name} ({stars}★)",
                            url=html_url,
                            source=f"{source_name} ({topic})",
                            category_hint=category,
                            summary=summary,
                            score=stars,
                            min_score=min_stars,
                            published_at=published_at,
                        )
                    )

        return items
