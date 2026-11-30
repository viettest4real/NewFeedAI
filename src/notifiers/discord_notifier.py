"""Discord Webhook notifier with <1900-char chunking and optional per-category channels."""

from __future__ import annotations

import logging
import os
import time
from collections import defaultdict

import httpx

from src.models import CategoryType, DigestItem, DigestResponse
from src.notifiers.base import (
    CATEGORY_HEADERS,
    PRIORITY_BADGES,
    BaseNotifier,
    chunk_blocks,
    group_items_by_category,
)

logger = logging.getLogger(__name__)


class DiscordNotifier(BaseNotifier):
    """Send formatted Vietnamese digests to unified or per-category Discord webhooks."""

    MAX_CHARS = 1850

    def __init__(self, timeout: float = 15.0) -> None:
        super().__init__(timeout=timeout)
        self.unified_webhook = os.getenv("DISCORD_WEBHOOK_URL", "").strip()
        self.category_webhooks: dict[CategoryType, str] = {
            "game_job_hanoi": os.getenv("DISCORD_WEBHOOK_JOBS", "").strip(),
            "ai_news": os.getenv("DISCORD_WEBHOOK_AI", "").strip(),
            "tech_breakthrough": os.getenv("DISCORD_WEBHOOK_TECH", "").strip(),
        }

    @property
    def name(self) -> str:
        return "Discord"

    def is_configured(self) -> bool:
        return bool(self.unified_webhook or any(self.category_webhooks.values()))

    def resolve_webhook(self, category: CategoryType) -> str:
        """Return category-specific webhook if set, falling back to unified webhook."""
        return self.category_webhooks.get(category) or self.unified_webhook

    def format_item_block(self, item: DigestItem) -> str:
        """Render one DigestItem for Discord, omitting action_hint if null."""
        badge = PRIORITY_BADGES.get(item.priority, "")
        lines = [f"{badge}**[{item.title}](<{item.url}>)**"]
        for bullet in item.bullets:
            lines.append(f"• {bullet}")
        if item.action_hint:
            lines.append(f"💡 *Gợi ý:* {item.action_hint}")
        return "\n".join(lines)

    def render_messages(self, digest: DigestResponse) -> dict[str, list[str]]:
        """Render Discord message chunks grouped by destination webhook URL."""
        grouped_categories = group_items_by_category(digest)
        blocks_by_webhook: dict[str, list[str]] = defaultdict(list)

        for category, items in grouped_categories:
            webhook_url = self.resolve_webhook(category)
            if not webhook_url:
                continue
            if not blocks_by_webhook[webhook_url]:
                blocks_by_webhook[webhook_url].append(f"# 📡 {digest.digest_title}")
            blocks_by_webhook[webhook_url].append(f"## {CATEGORY_HEADERS[category]}")
            for item in items:
                blocks_by_webhook[webhook_url].append(self.format_item_block(item))

        chunks_by_webhook: dict[str, list[str]] = {}
        for webhook_url, blocks in blocks_by_webhook.items():
            chunks_by_webhook[webhook_url] = chunk_blocks(blocks, max_chars=self.MAX_CHARS)

        return chunks_by_webhook

    def send(self, digest: DigestResponse) -> bool:
        if not self.is_configured():
            return False

        messages_by_webhook = self.render_messages(digest)
        if not messages_by_webhook:
            logger.info("Discord notifier: no matching webhook targets for digest items.")
            return True

        all_ok = True
        with httpx.Client(timeout=self.timeout) as client:
            for webhook_url, chunks in messages_by_webhook.items():
                for idx, chunk in enumerate(chunks):
                    ok = self._post_chunk(client, webhook_url, chunk)
                    if not ok:
                        all_ok = False
                    if idx < len(chunks) - 1:
                        time.sleep(0.4)
        return all_ok

    def _post_chunk(self, client: httpx.Client, webhook_url: str, content: str) -> bool:
        """Post one chunk to Discord webhook with basic 429 rate-limit retry."""
        payload = {"content": content}
        for attempt in range(2):
            try:
                response = client.post(webhook_url, json=payload)
                if response.status_code == 429:
                    retry_after = float(response.json().get("retry_after", 1.5))
                    time.sleep(min(retry_after, 10.0))
                    continue
                response.raise_for_status()
                return True
            except Exception as exc:
                if attempt == 0:
                    time.sleep(1.0)
                    continue
                logger.error("Failed to send Discord chunk: %s", exc)
                return False
        return False
