"""URL normalization, hash-based deduplication, and 7-day JSON persistence."""

from __future__ import annotations

import hashlib
import json
import logging
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Iterable, Optional
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

logger = logging.getLogger(__name__)

TRACKING_QUERY_PARAMS = frozenset(
    {
        "utm_source",
        "utm_medium",
        "utm_campaign",
        "utm_term",
        "utm_content",
        "utm_id",
        "ref",
        "ref_src",
        "ref_url",
        "trk",
        "trackingid",
        "refid",
        "position",
        "pagenum",
        "fbclid",
        "gclid",
        "mc_cid",
        "mc_eid",
    }
)


def normalize_url(url: str) -> str:
    """Normalize a URL by stripping fragments, tracking params, and redundant slashes."""
    raw = (url or "").strip()
    if not raw:
        return ""

    parts = urlsplit(raw)
    scheme = parts.scheme.lower() or "https"
    netloc = parts.netloc.lower()
    path = parts.path or ""
    if path != "/" and path.endswith("/"):
        path = path.rstrip("/")

    filtered_params = [
        (k, v)
        for k, v in parse_qsl(parts.query, keep_blank_values=False)
        if k.lower() not in TRACKING_QUERY_PARAMS
    ]
    filtered_params.sort(key=lambda item: (item[0], item[1]))
    query = urlencode(filtered_params)

    return urlunsplit((scheme, netloc, path, query, ""))


def url_hash(url: str) -> str:
    """Compute a stable 16-character SHA-256 prefix for a normalized URL."""
    normalized = normalize_url(url)
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()[:16]


class SeenStorage:
    """JSON-backed store of seen item URLs with automatic 7-day retention pruning."""

    def __init__(self, path: Path | str, retention_days: int = 7) -> None:
        self.path = Path(path)
        self.retention_days = max(1, int(retention_days))
        self.entries: dict[str, dict[str, str]] = {}
        self.load()

    def load(self) -> None:
        """Load seen items from disk, recovering safely if missing or malformed."""
        if not self.path.exists():
            self.entries = {}
            return
        try:
            raw_text = self.path.read_text(encoding="utf-8").strip()
            if not raw_text:
                self.entries = {}
                return
            data = json.loads(raw_text)
            if isinstance(data, dict):
                self.entries = {
                    str(k): v
                    for k, v in data.items()
                    if isinstance(v, dict) and "seen_at" in v
                }
            else:
                logger.warning("Unexpected format in %s; resetting store.", self.path)
                self.entries = {}
        except Exception as exc:
            logger.warning("Failed to load %s (%s); starting fresh.", self.path, exc)
            self.entries = {}

    def prune(self, now: Optional[datetime] = None) -> int:
        """Remove entries older than retention_days and return number pruned."""
        current = now or datetime.now(timezone.utc)
        if current.tzinfo is None:
            current = current.replace(tzinfo=timezone.utc)
        cutoff = current - timedelta(days=self.retention_days)

        kept: dict[str, dict[str, str]] = {}
        pruned_count = 0
        for item_hash, payload in self.entries.items():
            seen_raw = str(payload.get("seen_at", "")).strip()
            try:
                if seen_raw.endswith("Z"):
                    seen_raw = seen_raw[:-1] + "+00:00"
                seen_dt = datetime.fromisoformat(seen_raw)
                if seen_dt.tzinfo is None:
                    seen_dt = seen_dt.replace(tzinfo=timezone.utc)
                if seen_dt >= cutoff:
                    kept[item_hash] = payload
                else:
                    pruned_count += 1
            except ValueError:
                pruned_count += 1

        self.entries = kept
        return pruned_count

    def is_seen(self, url: str) -> bool:
        """Return True if the normalized URL has already been recorded."""
        normalized = normalize_url(url)
        if not normalized:
            return False
        return url_hash(normalized) in self.entries

    def mark_seen(self, urls: Iterable[str], now: Optional[datetime] = None) -> int:
        """Mark all provided URLs as seen at the given UTC timestamp."""
        current = now or datetime.now(timezone.utc)
        if current.tzinfo is None:
            current = current.replace(tzinfo=timezone.utc)
        iso_now = current.isoformat()

        added = 0
        for url in urls:
            normalized = normalize_url(url)
            if not normalized:
                continue
            item_hash = url_hash(normalized)
            if item_hash not in self.entries:
                added += 1
            self.entries[item_hash] = {
                "url": normalized,
                "seen_at": iso_now,
            }
        return added

    def save(self, now: Optional[datetime] = None) -> None:
        """Prune expired records and write JSON deterministically in UTF-8."""
        self.prune(now=now)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        serialized = json.dumps(self.entries, ensure_ascii=False, indent=2, sort_keys=True)
        self.path.write_text(serialized + "\n", encoding="utf-8")
