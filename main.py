"""CLI entry point for daily-radar 12-hour automated news and job digest."""

from __future__ import annotations

import argparse
import logging
import os
import sys
from pathlib import Path
from typing import Optional

from dotenv import load_dotenv

import src  # noqa: F401 - initializes PYTHONUTF8 and UTF-8 console stdio
from src.fetchers import fetch_all_sources
from src.models import DigestItem, DigestResponse
from src.notifiers import DiscordNotifier, TelegramNotifier, format_digest_plain
from src.processor import LLMClient, load_context_profile, prefilter_items
from src.storage import SeenStorage

ROOT_DIR = Path(__file__).resolve().parent


def setup_logging(log_path: Path) -> None:
    """Configure UTF-8 console and rotating-friendly file logging."""
    log_path.parent.mkdir(parents=True, exist_ok=True)
    formatter = logging.Formatter(
        "%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    stream_handler = logging.StreamHandler(sys.stdout)
    stream_handler.setFormatter(formatter)

    file_handler = logging.FileHandler(log_path, encoding="utf-8")
    file_handler.setFormatter(formatter)

    root_logger = logging.getLogger()
    root_logger.setLevel(logging.INFO)
    root_logger.handlers.clear()
    root_logger.addHandler(stream_handler)
    root_logger.addHandler(file_handler)


def build_test_digest() -> DigestResponse:
    """Create a realistic sample Vietnamese digest to test notification channels."""
    return DigestResponse(
        digest_title="Radar 12h - Bản Tin Kiểm Tra Hệ Thống",
        items=[
            DigestItem(
                category="game_job_hanoi",
                priority="urgent",
                title="[Hà Nội] Senior Unity Developer - Studio Game Mobile",
                bullets=[
                    "Tuyển dụng vị trí Unity/C# làm việc tại Cầu Giấy, Hà Nội, tập trung tối ưu hiệu năng và kiến trúc gameplay.",
                    "Yêu cầu từ 3 năm kinh nghiệm Unity, có lợi thế nếu từng tích hợp SDK quảng cáo và hệ thống build CI/CD.",
                ],
                action_hint="Hồ sơ phù hợp trực tiếp với kinh nghiệm Unity/C# tại Hà Nội — nên xem mô tả công việc và gửi CV sớm.",
                url="https://www.linkedin.com/jobs/view/sample-unity-hanoi",
            ),
            DigestItem(
                category="ai_news",
                priority="high",
                title="Ra mắt MCP Server nhẹ bằng Python hỗ trợ tự động hóa Unity Editor",
                bullets=[
                    "Dự án mã nguồn mở cho phép AI Agent đọc log console, kiểm tra scene hierarchy và chạy test Unity tự động.",
                ],
                action_hint="Có thể thử cài đặt repo này để tăng tốc workflow debug và tự động hóa tác vụ lặp trong Unity.",
                url="https://github.com/example/unity-mcp-bridge",
            ),
            DigestItem(
                category="tech_breakthrough",
                priority="normal",
                title="80 Level tổng hợp quy trình tối ưu shader cho thiết bị di động tầm trung",
                bullets=[
                    "Bài viết chia sẻ kỹ thuật giảm draw call và tối ưu overdraw khi render ánh sáng thời gian thực trên mobile.",
                ],
                action_hint=None,
                url="https://80.lv/articles/sample-mobile-shader-optimization",
            ),
        ],
    )


def parse_args(argv: Optional[list[str]] = None) -> argparse.Namespace:
    """Parse CLI flags for daily-radar."""
    parser = argparse.ArgumentParser(
        prog="daily-radar",
        description="Lightweight 12-hour News & Job Aggregator (Vietnamese digest via Gemini/Groq + Discord/Telegram).",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Fetch, pre-filter, and summarize with AI, print result to console without notifying or updating seen_items.json.",
    )
    parser.add_argument(
        "--test-notify",
        action="store_true",
        help="Send a sample Vietnamese digest to all configured Discord/Telegram channels immediately.",
    )
    parser.add_argument(
        "--max-items",
        type=int,
        default=0,
        help="Maximum number of pre-filtered items sent to the LLM (0 = no extra cap beyond 120-item safety ceiling).",
    )
    parser.add_argument(
        "--config",
        type=str,
        default=str(ROOT_DIR / "config" / "sources.yaml"),
        help="Path to sources.yaml configuration file.",
    )
    return parser.parse_args(argv)


def dispatch_notifications(digest: DigestResponse) -> tuple[int, int]:
    """Send digest to all configured notifiers. Returns (configured_count, success_count)."""
    notifiers = [DiscordNotifier(), TelegramNotifier()]
    configured = [notifier for notifier in notifiers if notifier.is_configured()]
    if not configured:
        return 0, 0

    success_count = 0
    for notifier in configured:
        if notifier.send(digest):
            logging.info("Delivered digest via %s.", notifier.name)
            success_count += 1
        else:
            logging.error("Delivery failed for %s.", notifier.name)
    return len(configured), success_count


def main(argv: Optional[list[str]] = None) -> int:
    os.environ.setdefault("PYTHONUTF8", "1")
    load_dotenv(dotenv_path=ROOT_DIR / ".env", override=False)
    setup_logging(ROOT_DIR / "data" / "run.log")

    args = parse_args(argv)

    if args.test_notify:
        sample_digest = build_test_digest()
        configured_count, success_count = dispatch_notifications(sample_digest)
        if configured_count == 0:
            logging.error(
                "No notification channel configured. Set DISCORD_WEBHOOK_URL or TELEGRAM_BOT_TOKEN + TELEGRAM_CHAT_ID in .env."
            )
            return 1
        if success_count == 0:
            logging.error("Test notification failed on all configured channels.")
            return 1
        logging.info("Test notification completed (%d/%d channels succeeded).", success_count, configured_count)
        return 0

    config_path = Path(args.config)
    if not config_path.is_absolute():
        config_path = ROOT_DIR / config_path

    raw_items, settings = fetch_all_sources(config_path)
    logging.info("Total raw items fetched across all sources: %d", len(raw_items))

    retention_days = int(settings.get("seen_retention_days", 7) or 7)
    max_age_hours = int(settings.get("max_age_hours", 36) or 36)
    summary_max_chars = int(settings.get("summary_max_chars", 200) or 200)

    storage = SeenStorage(ROOT_DIR / "data" / "seen_items.json", retention_days=retention_days)
    filtered_items = prefilter_items(
        raw_items,
        storage=storage,
        max_age_hours=max_age_hours,
        summary_max_chars=summary_max_chars,
        max_items=max(0, int(args.max_items)),
    )
    logging.info("Items remaining after zero-token prefilter: %d", len(filtered_items))

    if not filtered_items:
        logging.info("No new items found since the last digest run.")
        if not args.dry_run:
            storage.save()
        return 0

    context_profile = load_context_profile(ROOT_DIR / "config" / "context_profile.txt")
    llm_client = LLMClient()
    digest = llm_client.summarize(filtered_items, context_profile=context_profile)

    if args.dry_run:
        print("\n" + format_digest_plain(digest) + "\n")
        logging.info("Dry-run completed. Notifications skipped and seen_items.json not modified.")
        return 0

    if not digest.items:
        logging.info("LLM returned 0 curated items after filtering; updating seen store.")
        storage.mark_seen([item.url for item in filtered_items])
        storage.save()
        return 0

    configured_count, success_count = dispatch_notifications(digest)
    if configured_count == 0:
        logging.warning("No notification channels configured; printing digest to console instead.")
        print("\n" + format_digest_plain(digest) + "\n")
    elif success_count == 0:
        logging.error("All configured notification channels failed; keeping items unseen for retry.")
        return 1

    urls_to_mark = [item.url for item in filtered_items] + [item.url for item in digest.items]
    storage.mark_seen(urls_to_mark)
    storage.save()
    logging.info("Digest run finished successfully. Marked %d URLs as seen.", len(filtered_items))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
