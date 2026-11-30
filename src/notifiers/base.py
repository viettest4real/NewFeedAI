"""Abstract base notifier, shared category metadata, and safe message chunking."""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections import defaultdict

from src.models import CategoryType, DigestItem, DigestResponse

CATEGORY_ORDER: tuple[CategoryType, ...] = (
    "game_job_hanoi",
    "ai_news",
    "tech_breakthrough",
)

CATEGORY_HEADERS: dict[CategoryType, str] = {
    "game_job_hanoi": "🎯 VIỆC LÀM GAME / IT TẠI HÀ NỘI",
    "ai_news": "🤖 TIN AI MỚI NHẤT & REPO NỔI BẬT",
    "tech_breakthrough": "🚀 ĐỘT PHÁ CÔNG NGHỆ & GAME TECH",
}

PRIORITY_BADGES: dict[str, str] = {
    "urgent": "🔴 [KHẨN] ",
    "high": "🔥 ",
    "normal": "📌 ",
}


def group_items_by_category(
    digest: DigestResponse,
) -> list[tuple[CategoryType, list[DigestItem]]]:
    """Group DigestItem objects in display category order, omitting empty categories."""
    grouped: dict[CategoryType, list[DigestItem]] = defaultdict(list)
    for item in digest.items:
        grouped[item.category].append(item)
    return [(cat, grouped[cat]) for cat in CATEGORY_ORDER if grouped.get(cat)]


def chunk_blocks(
    blocks: list[str],
    max_chars: int,
    separator: str = "\n\n",
) -> list[str]:
    """Pack atomic text blocks into chunks guaranteed not to exceed max_chars."""
    if max_chars <= 0:
        raise ValueError("max_chars must be positive")

    chunks: list[str] = []
    current = ""

    def _flush() -> None:
        nonlocal current
        if current:
            chunks.append(current)
            current = ""

    for raw_block in blocks:
        block = raw_block.strip()
        if not block:
            continue

        if len(block) > max_chars:
            _flush()
            # Split oversized block on line boundaries first, falling back to slices.
            lines = block.splitlines()
            sub = ""
            for line in lines:
                if len(line) > max_chars:
                    if sub:
                        chunks.append(sub)
                        sub = ""
                    for i in range(0, len(line), max_chars):
                        chunks.append(line[i : i + max_chars])
                    continue
                candidate = f"{sub}\n{line}" if sub else line
                if len(candidate) <= max_chars:
                    sub = candidate
                else:
                    chunks.append(sub)
                    sub = line
            if sub:
                chunks.append(sub)
            continue

        candidate = f"{current}{separator}{block}" if current else block
        if len(candidate) <= max_chars:
            current = candidate
        else:
            _flush()
            current = block

    _flush()
    return chunks


def format_digest_plain(digest: DigestResponse) -> str:
    """Render a clean plain-text Vietnamese digest for terminal preview (--dry-run)."""
    lines: list[str] = [f"=== {digest.digest_title} ==="]
    grouped = group_items_by_category(digest)
    if not grouped:
        lines.append("Không có tin mới phù hợp trong 12 giờ qua.")
        return "\n".join(lines)

    for category, items in grouped:
        lines.append("")
        lines.append(CATEGORY_HEADERS[category])
        lines.append("-" * len(CATEGORY_HEADERS[category]))
        for item in items:
            badge = PRIORITY_BADGES.get(item.priority, "")
            lines.append(f"{badge}{item.title}")
            for bullet in item.bullets:
                lines.append(f"  - {bullet}")
            if item.action_hint:
                lines.append(f"  💡 Gợi ý: {item.action_hint}")
            lines.append(f"  🔗 {item.url}")

    return "\n".join(lines)


class BaseNotifier(ABC):
    """Abstract interface for notification channels."""

    def __init__(self, timeout: float = 15.0) -> None:
        self.timeout = float(timeout)

    @property
    @abstractmethod
    def name(self) -> str:
        """Human-readable channel identifier."""

    @abstractmethod
    def is_configured(self) -> bool:
        """Return True if required environment variables are set."""

    @abstractmethod
    def send(self, digest: DigestResponse) -> bool:
        """Format and deliver a DigestResponse. Returns True on success."""
