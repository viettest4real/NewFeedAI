"""Unit tests for deduplication, zero-token prefiltering, LLM parsing, and notifiers."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from src.fetchers.base import BaseFetcher
from src.fetchers.registry import load_sources_config
from src.models import CategoryType, DigestItem, DigestResponse, RawItem
from src.notifiers.discord_notifier import DiscordNotifier
from src.notifiers.telegram_notifier import TelegramNotifier
from src.processor.llm_client import parse_digest_json, split_into_llm_chunks
from src.processor.prefilter import build_llm_payload, prefilter_items, truncate_summary
from src.processor.prompts import load_context_profile
from src.storage import SeenStorage, normalize_url


def test_normalize_url_and_seen_storage_pruning(tmp_path: Path) -> None:
    url_a = "https://example.com/jobs/123/?utm_source=rss&trk=abc&id=99#top"
    url_b = "HTTPS://EXAMPLE.COM/jobs/123?id=99&fbclid=xyz"
    assert normalize_url(url_a) == "https://example.com/jobs/123?id=99"
    assert normalize_url(url_a) == normalize_url(url_b)

    store_file = tmp_path / "seen_items.json"
    now = datetime(2026, 11, 26, 12, 0, tzinfo=timezone.utc)
    storage = SeenStorage(store_file, retention_days=7)

    storage.mark_seen(["https://example.com/old-item"], now=now - timedelta(days=8))
    storage.mark_seen([url_a], now=now - timedelta(days=2))
    storage.save(now=now)

    reloaded = SeenStorage(store_file, retention_days=7)
    assert reloaded.is_seen(url_b) is True
    assert reloaded.is_seen("https://example.com/old-item") is False
    assert len(reloaded.entries) == 1


def test_prefilter_dedup_min_score_freshness_and_truncation(tmp_path: Path) -> None:
    now = datetime(2026, 11, 26, 12, 0, tzinfo=timezone.utc)
    storage = SeenStorage(tmp_path / "seen.json", retention_days=7)
    storage.mark_seen(["https://example.com/already-seen"], now=now)

    long_summary = "Unity optimization guide " + ("A" * 250)
    items = [
        RawItem(
            title="Already seen",
            url="https://example.com/already-seen?utm_source=x",
            source="RSS",
            category_hint="ai_news",
            score=500,
            published_at=now,
        ),
        RawItem(
            title="Low score item",
            url="https://example.com/low-score",
            source="HN",
            category_hint="ai_news",
            score=40,
            min_score=100,
            published_at=now,
        ),
        RawItem(
            title="Stale item",
            url="https://example.com/stale",
            source="Blog",
            category_hint="tech_breakthrough",
            score=20,
            published_at=now - timedelta(hours=72),
        ),
        RawItem(
            title="Duplicate A",
            url="https://example.com/dup?utm_medium=social",
            source="S1",
            category_hint="game_job_hanoi",
            summary=long_summary,
            score=10,
            published_at=now - timedelta(hours=2),
        ),
        RawItem(
            title="Duplicate B",
            url="https://example.com/dup",
            source="S2",
            category_hint="game_job_hanoi",
            summary="Should be deduplicated",
            score=10,
            published_at=now - timedelta(hours=1),
        ),
        RawItem(
            title="Fresh Tech",
            url="https://80.lv/articles/new-shader",
            source="80.lv",
            category_hint="tech_breakthrough",
            summary="Shader workflow",
            score=30,
            published_at=now - timedelta(hours=3),
        ),
    ]

    filtered = prefilter_items(
        items,
        storage=storage,
        max_age_hours=36,
        summary_max_chars=200,
        now=now,
    )
    assert len(filtered) == 2
    assert [it.url for it in filtered] == [
        "https://example.com/dup?utm_medium=social",
        "https://80.lv/articles/new-shader",
    ]
    assert len(filtered[0].summary) <= 200
    assert filtered[0].summary.endswith("...")
    assert truncate_summary("   hello   world  ", 200) == "hello world"

    payload = build_llm_payload(filtered)
    assert set(payload[0].keys()) == {"title", "source", "category_hint", "url", "summary"}


def test_split_into_llm_chunks_batching() -> None:
    def make_items(count: int) -> list[RawItem]:
        cats: tuple[CategoryType, ...] = ("game_job_hanoi", "ai_news", "tech_breakthrough")
        return [
            RawItem(
                title=f"Item {i}",
                url=f"https://example.com/item/{i}",
                source="Test",
                category_hint=cats[i % 3],
                score=i,
            )
            for i in range(count)
        ]

    chunks_single = split_into_llm_chunks(make_items(45), chunk_limit=60)
    assert len(chunks_single) == 1
    assert len(chunks_single[0]) == 45

    chunks_two = split_into_llm_chunks(make_items(85), chunk_limit=60)
    assert len(chunks_two) == 2
    assert all(len(c) <= 60 for c in chunks_two)
    assert sum(len(c) for c in chunks_two) == 85

    chunks_capped = split_into_llm_chunks(make_items(150), chunk_limit=60)
    assert len(chunks_capped) == 2
    assert all(len(c) <= 60 for c in chunks_capped)
    assert sum(len(c) for c in chunks_capped) == 120


def test_parse_digest_json_and_action_hint_normalization() -> None:
    raw_json = """```json
    {
      "digest_title": "Radar 12h - Tối 26/11",
      "items": [
        {
          "category": "game_job_hanoi",
          "priority": "urgent",
          "title": "Senior Unity Developer tại Hà Nội",
          "bullets": ["Làm việc hybrid tại Cầu Giấy.", "Lương thỏa thuận cạnh tranh.", "Extra ignored bullet"],
          "action_hint": "Phù hợp trực tiếp với kinh nghiệm Unity/C# của bạn.",
          "url": "https://example.com/job/1"
        },
        {
          "category": "ai_news",
          "priority": "normal",
          "title": "Quỹ đầu tư AI gọi vốn vòng mới",
          "bullets": ["Doanh nghiệp công bố vòng gọi vốn Series B."],
          "action_hint": "null",
          "url": "https://example.com/news/2"
        },
        {
          "category": "tech_breakthrough",
          "priority": "high",
          "title": "Công nghệ nén texture mới",
          "bullets": ["Giảm dung lượng VRAM trên mobile."],
          "action_hint": "",
          "url": "https://example.com/tech/3"
        }
      ]
    }
    ```"""
    parsed = parse_digest_json(raw_json)
    assert parsed.digest_title == "Radar 12h - Tối 26/11"
    assert len(parsed.items) == 3
    assert len(parsed.items[0].bullets) == 2
    assert parsed.items[0].action_hint == "Phù hợp trực tiếp với kinh nghiệm Unity/C# của bạn."
    assert parsed.items[1].action_hint is None
    assert parsed.items[2].action_hint is None


def test_discord_formatting_omits_null_hint_and_chunks_under_1900(monkeypatch: Any) -> None:
    monkeypatch.setenv("DISCORD_WEBHOOK_URL", "https://discord.com/api/webhooks/000/unified")
    monkeypatch.delenv("DISCORD_WEBHOOK_JOBS", raising=False)
    monkeypatch.delenv("DISCORD_WEBHOOK_AI", raising=False)
    monkeypatch.delenv("DISCORD_WEBHOOK_TECH", raising=False)

    items = [
        DigestItem(
            category="game_job_hanoi",
            priority="urgent",
            title="Unity Dev Hà Nội",
            bullets=["Phát triển game mobile 3D."],
            action_hint="Nên ứng tuyển ngay vì khớp 100% stack.",
            url="https://example.com/job/hanoi",
        ),
        DigestItem(
            category="ai_news",
            priority="normal",
            title="Tin AI tổng quát không liên quan trực tiếp",
            bullets=["Báo cáo thị trường AI toàn cầu."],
            action_hint=None,
            url="https://example.com/ai/general",
        ),
    ]
    # Add extra long items to force multi-chunk splitting under 1900 chars.
    for i in range(18):
        items.append(
            DigestItem(
                category="tech_breakthrough",
                priority="high",
                title=f"Bài viết công nghệ số {i} về tối ưu rendering pipeline",
                bullets=[f"Phân tích kỹ thuật tối ưu shader và memory layout cho engine game bản số {i}."],
                action_hint=None,
                url=f"https://example.com/tech/{i}",
            )
        )

    digest = DigestResponse(digest_title="Radar 12h Test", items=items)
    notifier = DiscordNotifier()
    assert notifier.is_configured() is True

    rendered = notifier.render_messages(digest)
    chunks = rendered["https://discord.com/api/webhooks/000/unified"]
    assert len(chunks) >= 2
    assert all(len(c) < 1900 for c in chunks)

    full_text = "\n".join(chunks)
    assert full_text.count("Gợi ý:") == 1
    assert "Nên ứng tuyển ngay vì khớp 100% stack." in full_text


def test_telegram_escaping_omits_null_hint_and_chunks_under_3900(monkeypatch: Any) -> None:
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "123:abc")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "999999")

    items = [
        DigestItem(
            category="ai_news",
            priority="high",
            title="Tool C++ & Unity <v2.0> hỗ trợ MCP",
            bullets=["Tối ưu <Scene> & AssetBundle tự động."],
            action_hint="Thử tích hợp vào tool C# & Unity ngay.",
            url="https://example.com/repo?a=1&b=2",
        ),
        DigestItem(
            category="tech_breakthrough",
            priority="normal",
            title="Tin tức phần cứng phổ thông",
            bullets=["Sản phẩm tiêu dùng không liên quan dev."],
            action_hint=None,
            url="https://example.com/hardware",
        ),
    ]
    for i in range(30):
        items.append(
            DigestItem(
                category="tech_breakthrough",
                priority="normal",
                title=f"Cập nhật công nghệ thứ {i} với nội dung dài để kiểm tra chia nhỏ tin nhắn",
                bullets=[f"Chi tiết kỹ thuật về hệ thống phân tán và đồ họa thời gian thực số {i}."],
                action_hint=None,
                url=f"https://example.com/long/{i}",
            )
        )

    digest = DigestResponse(digest_title="Radar <12h> & Test", items=items)
    notifier = TelegramNotifier()
    assert notifier.is_configured() is True

    chunks = notifier.render_chunks(digest)
    assert len(chunks) >= 2
    assert all(len(c) < 3900 for c in chunks)

    full_html = "\n".join(chunks)
    assert "&lt;v2.0&gt;" in full_html
    assert "C# &amp; Unity" in full_html
    assert "a=1&amp;b=2" in full_html
    assert full_html.count("Gợi ý:") == 1


def test_base_fetcher_safe_fetch_fault_tolerance() -> None:
    class FailingFetcher(BaseFetcher):
        def fetch(self, source_cfg: dict[str, Any], category: CategoryType) -> list[RawItem]:
            raise RuntimeError("Simulated HTTP timeout")

    fetcher = FailingFetcher()
    result = fetcher.safe_fetch({"name": "Broken Source"}, "ai_news")
    assert result == []


def test_repo_configs_load_cleanly() -> None:
    root = Path(__file__).resolve().parent.parent
    cfg = load_sources_config(root / "config" / "sources.yaml")
    categories = cfg.get("categories") or {}
    assert set(categories.keys()) == {"game_job_hanoi", "ai_news", "tech_breakthrough"}

    profile = load_context_profile(root / "config" / "context_profile.txt")
    assert "Unity" in profile
    assert "Hanoi" in profile
