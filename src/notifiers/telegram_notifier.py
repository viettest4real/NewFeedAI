"""Telegram Bot API notifier with HTML escaping and safe <3900-char chunking."""

from __future__ import annotations

import html
import logging
import os
import time

import httpx

from src.models import DigestItem, DigestResponse
from src.notifiers.base import (
    CATEGORY_HEADERS,
    PRIORITY_BADGES,
    BaseNotifier,
    chunk_blocks,
    group_items_by_category,
)

logger = logging.getLogger(__name__)


def escape_telegram_html(text: str) -> str:
    """Escape HTML special characters safely for Telegram HTML parse_mode."""
    return html.escape(str(text or ""), quote=True)


class TelegramNotifier(BaseNotifier):
    """Send formatted Vietnamese digests via Telegram Bot API."""

    MAX_CHARS = 3800

    def __init__(self, timeout: float = 15.0) -> None:
        super().__init__(timeout=timeout)
        self.bot_token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
        self.chat_id = os.getenv("TELEGRAM_CHAT_ID", "").strip()

    @property
    def name(self) -> str:
        return "Telegram"

    def is_configured(self) -> bool:
        return bool(self.bot_token and self.chat_id)

    def format_item_block(self, item: DigestItem) -> str:
        """Render one DigestItem in Telegram-safe HTML, omitting action_hint if null."""
        badge = escape_telegram_html(PRIORITY_BADGES.get(item.priority, ""))
        safe_title = escape_telegram_html(item.title)
        safe_url = escape_telegram_html(item.url)
        lines = [f'{badge}<a href="{safe_url}"><b>{safe_title}</b></a>']
        for bullet in item.bullets:
            lines.append(f"• {escape_telegram_html(bullet)}")
        if item.action_hint:
            lines.append(f"💡 <i>Gợi ý:</i> {escape_telegram_html(item.action_hint)}")
        return "\n".join(lines)

    def render_chunks(self, digest: DigestResponse) -> list[str]:
        """Render digest into HTML-safe Telegram message chunks under 3900 chars."""
        grouped_categories = group_items_by_category(digest)
        if not grouped_categories:
            return []

        blocks: list[str] = [f"📡 <b>{escape_telegram_html(digest.digest_title)}</b>"]
        for category, items in grouped_categories:
            blocks.append(f"<b>{escape_telegram_html(CATEGORY_HEADERS[category])}</b>")
            for item in items:
                blocks.append(self.format_item_block(item))

        return chunk_blocks(blocks, max_chars=self.MAX_CHARS)

    def send(self, digest: DigestResponse) -> bool:
        if not self.is_configured():
            return False

        chunks = self.render_chunks(digest)
        if not chunks:
            return True

        endpoint = f"https://api.telegram.org/bot{self.bot_token}/sendMessage"
        all_ok = True

        with httpx.Client(timeout=self.timeout) as client:
            for idx, chunk in enumerate(chunks):
                ok = self._post_chunk(client, endpoint, chunk)
                if not ok:
                    all_ok = False
                if idx < len(chunks) - 1:
                    time.sleep(0.4)

        return all_ok

    def _post_chunk(self, client: httpx.Client, endpoint: str, html_text: str) -> bool:
        payload = {
            "chat_id": self.chat_id,
            "text": html_text,
            "parse_mode": "HTML",
            "link_preview_options": {"is_disabled": True},
        }
        try:
            response = client.post(endpoint, json=payload)
            response.raise_for_status()
            data = response.json()
            if not data.get("ok", False):
                logger.error("Telegram API returned error: %s", data)
                return False
            return True
        except Exception as exc:
            logger.error("Failed to send Telegram chunk: %s", exc)
            return False
