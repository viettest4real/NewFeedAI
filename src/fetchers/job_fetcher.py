"""Job fetchers: LinkedIn public guest API, TopDev JSON API, and optional Gmail IMAP."""

from __future__ import annotations

import email
import imaplib
import logging
import os
from datetime import datetime, timedelta, timezone
from email.header import decode_header
from typing import Any
from urllib.parse import urlsplit

from bs4 import BeautifulSoup

from src.fetchers.base import BaseFetcher
from src.models import CategoryType, RawItem

logger = logging.getLogger(__name__)

_IMAP_MONTHS = (
    "Jan",
    "Feb",
    "Mar",
    "Apr",
    "May",
    "Jun",
    "Jul",
    "Aug",
    "Sep",
    "Oct",
    "Nov",
    "Dec",
)


class LinkedInJobsFetcher(BaseFetcher):
    """Fetch public job listings from LinkedIn's guest search endpoint."""

    GUEST_SEARCH_URL = "https://www.linkedin.com/jobs-guest/jobs/api/seeMoreJobPostings/search"

    def fetch(self, source_cfg: dict[str, Any], category: CategoryType) -> list[RawItem]:
        source_name = str(source_cfg.get("name", "LinkedIn Jobs"))
        keywords = [str(k).strip() for k in source_cfg.get("keywords", ["Unity", "Game Developer"]) if str(k).strip()]
        location = str(source_cfg.get("location", "Hanoi, Vietnam")).strip()
        time_filter = str(source_cfg.get("time_filter", "r86400")).strip()
        max_per_kw = int(source_cfg.get("max_items_per_keyword", 8) or 8)

        seen_links: set[str] = set()
        items: list[RawItem] = []

        with self.create_client() as client:
            for keyword in keywords:
                response = client.get(
                    self.GUEST_SEARCH_URL,
                    params={
                        "keywords": keyword,
                        "location": location,
                        "f_TPR": time_filter,
                        "start": 0,
                    },
                )
                response.raise_for_status()
                soup = BeautifulSoup(response.text, "html.parser")
                cards = soup.select("li")

                kw_count = 0
                for card in cards:
                    link_tag = card.select_one("a.base-card__full-link") or card.select_one("a[href*='/jobs/view/']")
                    title_tag = card.select_one("h3.base-search-card__title") or card.select_one("h3")
                    if not link_tag or not title_tag:
                        continue

                    job_url = str(link_tag.get("href", "")).strip()
                    title = " ".join(title_tag.get_text(" ", strip=True).split())
                    if not job_url or not title:
                        continue

                    base_url = job_url.split("?")[0]
                    if base_url in seen_links:
                        continue
                    seen_links.add(base_url)

                    company_tag = card.select_one("h4.base-search-card__subtitle") or card.select_one("h4")
                    loc_tag = card.select_one("span.job-search-card__location")
                    time_tag = card.select_one("time[datetime]")

                    company = " ".join(company_tag.get_text(" ", strip=True).split()) if company_tag else ""
                    job_loc = " ".join(loc_tag.get_text(" ", strip=True).split()) if loc_tag else location
                    published_at = self.parse_datetime(time_tag.get("datetime") if time_tag else None)

                    display_title = f"{title} - {company}" if company else title
                    summary = f"Keyword: {keyword} | Company: {company or 'N/A'} | Location: {job_loc}"

                    items.append(
                        RawItem(
                            title=display_title,
                            url=job_url,
                            source=source_name,
                            category_hint=category,
                            summary=summary,
                            score=10,
                            published_at=published_at,
                        )
                    )
                    kw_count += 1
                    if kw_count >= max_per_kw:
                        break

        return items


class TopDevJobsFetcher(BaseFetcher):
    """Fetch Game/Unity jobs in Hanoi from the TopDev public JSON API."""

    DEFAULT_URL = "https://api.topdev.vn/td/v2/jobs"

    def fetch(self, source_cfg: dict[str, Any], category: CategoryType) -> list[RawItem]:
        source_name = str(source_cfg.get("name", "TopDev Jobs"))
        url = str(source_cfg.get("url", self.DEFAULT_URL)).strip()
        keywords = [str(k).lower() for k in source_cfg.get("keywords", ["unity", "game", "c++", "c#"])]
        location_kws = [str(loc).lower() for loc in source_cfg.get("location_keywords", ["ha noi", "hà nội", "hanoi"])]
        max_items = int(source_cfg.get("max_items", 10) or 10)

        with self.create_client() as client:
            response = client.get(
                url,
                params={
                    "fields[job]": "id,title,company,addresses,skills_arr,detail_url,published",
                    "page": 1,
                    "limit": 40,
                },
            )
            response.raise_for_status()
            payload = response.json()

        raw_jobs = payload.get("data", []) if isinstance(payload, dict) else []
        if not isinstance(raw_jobs, list):
            return []

        items: list[RawItem] = []
        for job in raw_jobs:
            if not isinstance(job, dict):
                continue
            title = str(job.get("title", "")).strip()
            detail_url = str(job.get("detail_url", "")).strip()
            if not title or not detail_url:
                continue

            company_info = job.get("company") if isinstance(job.get("company"), dict) else {}
            company_name = str(company_info.get("display_name", "")).strip()
            skills = job.get("skills_arr") or []
            skills_text = ", ".join(str(s) for s in skills if s)

            addresses = job.get("addresses") if isinstance(job.get("addresses"), dict) else {}
            full_addr = " ".join(str(x) for x in addresses.get("full_addresses", []) if x)
            addr_text = f"{full_addr} {addresses.get('address_region_ids', '')}".lower()

            search_blob = f"{title} {skills_text} {company_name}".lower()
            if keywords and not any(kw in search_blob for kw in keywords):
                continue
            if location_kws and addr_text.strip() and not any(loc in addr_text for loc in location_kws):
                continue

            published_info = job.get("published") if isinstance(job.get("published"), dict) else {}
            published_at = self.parse_datetime(published_info.get("date"))
            display_title = f"{title} - {company_name}" if company_name else title
            summary = f"Skills: {skills_text or 'Game/IT'} | Location: {full_addr or 'Ha Noi'}"

            items.append(
                RawItem(
                    title=display_title,
                    url=detail_url,
                    source=source_name,
                    category_hint=category,
                    summary=summary,
                    score=10,
                    published_at=published_at,
                )
            )
            if len(items) >= max_items:
                break

        return items


class GmailImapJobFetcher(BaseFetcher):
    """Optional Gmail IMAP reader for ITviec and TopCV job alert emails."""

    _EXCLUDED_LINK_SUBSTRINGS = (
        "unsubscribe",
        "opt-out",
        "privacy",
        "terms",
        "facebook.com",
        "linkedin.com/company",
        "youtube.com",
        "play.google.com",
        "apps.apple.com",
        "manage-alert",
        "settings",
    )

    def fetch(self, source_cfg: dict[str, Any], category: CategoryType) -> list[RawItem]:
        gmail_address = os.getenv("GMAIL_ADDRESS", "").strip()
        gmail_password = os.getenv("GMAIL_APP_PASSWORD", "").strip()
        if not gmail_address or not gmail_password:
            logger.info("Gmail IMAP skipped: GMAIL_ADDRESS or GMAIL_APP_PASSWORD not set.")
            return []

        source_name = str(source_cfg.get("name", "Gmail Job Alerts"))
        imap_host = str(source_cfg.get("imap_host", "imap.gmail.com")).strip()
        imap_port = int(source_cfg.get("imap_port", 993) or 993)
        senders = [str(s).lower() for s in source_cfg.get("senders", ["itviec.com", "topcv.vn"])]
        lookback_days = int(source_cfg.get("lookback_days", 1) or 1)
        max_items = int(source_cfg.get("max_items", 10) or 10)

        since_dt = datetime.now(timezone.utc) - timedelta(days=max(1, lookback_days))
        since_str = f"{since_dt.day:02d}-{_IMAP_MONTHS[since_dt.month - 1]}-{since_dt.year}"

        conn: imaplib.IMAP4_SSL | None = None
        items: list[RawItem] = []
        seen_urls: set[str] = set()

        try:
            conn = imaplib.IMAP4_SSL(imap_host, imap_port, timeout=self.timeout)
            conn.login(gmail_address, gmail_password)
            conn.select("INBOX", readonly=True)

            status, data = conn.search(None, f'(SINCE "{since_str}")')
            if status != "OK" or not data or not data[0]:
                return []

            msg_ids = data[0].split()[-30:]
            for msg_id in reversed(msg_ids):
                fetch_status, msg_data = conn.fetch(msg_id, "(RFC822)")
                if fetch_status != "OK" or not msg_data:
                    continue

                raw_bytes = None
                for part in msg_data:
                    if isinstance(part, tuple) and len(part) >= 2:
                        raw_bytes = part[1]
                        break
                if not raw_bytes:
                    continue

                message = email.message_from_bytes(raw_bytes)
                sender_header = self._decode_mime_header(message.get("From", "")).lower()
                if senders and not any(s in sender_header for s in senders):
                    continue

                subject = self._decode_mime_header(message.get("Subject", "Job Alert"))
                html_body = self._extract_html_body(message)
                if not html_body:
                    continue

                soup = BeautifulSoup(html_body, "html.parser")
                for anchor in soup.select("a[href]"):
                    href = str(anchor.get("href", "")).strip()
                    text = " ".join(anchor.get_text(" ", strip=True).split())
                    if not href.startswith("http") or len(text) < 8:
                        continue
                    lower_href = href.lower()
                    if any(bad in lower_href for bad in self._EXCLUDED_LINK_SUBSTRINGS):
                        continue
                    parsed_host = urlsplit(href).netloc.lower()
                    if senders and not any(s in parsed_host for s in senders):
                        continue
                    if href in seen_urls:
                        continue
                    seen_urls.add(href)

                    items.append(
                        RawItem(
                            title=text,
                            url=href,
                            source=source_name,
                            category_hint=category,
                            summary=f"Email alert: {subject}",
                            score=10,
                            published_at=datetime.now(timezone.utc),
                        )
                    )
                    if len(items) >= max_items:
                        return items
        finally:
            if conn is not None:
                try:
                    conn.close()
                except Exception:
                    pass
                try:
                    conn.logout()
                except Exception:
                    pass

        return items

    @staticmethod
    def _decode_mime_header(value: str) -> str:
        parts = decode_header(value or "")
        decoded: list[str] = []
        for chunk, charset in parts:
            if isinstance(chunk, bytes):
                decoded.append(chunk.decode(charset or "utf-8", errors="replace"))
            else:
                decoded.append(str(chunk))
        return "".join(decoded)

    @staticmethod
    def _extract_html_body(message: email.message.Message) -> str:
        if message.is_multipart():
            for part in message.walk():
                if part.get_content_type() == "text/html":
                    payload = part.get_payload(decode=True)
                    if payload:
                        charset = part.get_content_charset() or "utf-8"
                        return payload.decode(charset, errors="replace")
        elif message.get_content_type() == "text/html":
            payload = message.get_payload(decode=True)
            if payload:
                charset = message.get_content_charset() or "utf-8"
                return payload.decode(charset, errors="replace")
        return ""
