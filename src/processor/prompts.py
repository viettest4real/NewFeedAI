"""Prompt builders that inject config/context_profile.txt for conditional action hints."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

DEFAULT_PROFILE_FALLBACK = (
    "Unity/C# Game Developer in Hanoi interested in AI Agents, MCP tooling, "
    "lightweight Python automation, and Game/IT jobs in Hanoi."
)


def load_context_profile(profile_path: Path | str = "config/context_profile.txt") -> str:
    """Load the user's context profile, stripping comment lines."""
    path = Path(profile_path)
    if not path.exists():
        return DEFAULT_PROFILE_FALLBACK

    lines: list[str] = []
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        stripped = raw_line.strip()
        if stripped.startswith("#"):
            continue
        lines.append(raw_line)

    cleaned = "\n".join(lines).strip()
    return cleaned or DEFAULT_PROFILE_FALLBACK


def build_system_prompt(context_profile: str) -> str:
    """Construct the strict JSON summarization prompt with conditional action_hint rules."""
    return f"""You are a sharp technical editor producing a concise 12-hour developer & job digest in Vietnamese.

USER CONTEXT PROFILE (used ONLY to decide `action_hint`):
\"\"\"
{context_profile}
\"\"\"

STRICT OUTPUT FORMAT:
Return ONLY valid JSON matching this exact structure (no markdown fences, no commentary):
{{
  "digest_title": "string (short Vietnamese title with timeframe, e.g. 'Radar 12h - Sáng 26/11')",
  "items": [
    {{
      "category": "game_job_hanoi | ai_news | tech_breakthrough",
      "priority": "urgent | high | normal",
      "title": "Short, clear Vietnamese title (keep technical terms like Unity, C#, MCP, LLM in English)",
      "bullets": [
        "Concise takeaway 1 in Vietnamese (max 1 sentence)",
        "Concise takeaway 2 in Vietnamese (optional, max 1 sentence)"
      ],
      "action_hint": "Practical 1-sentence Vietnamese suggestion tied to USER CONTEXT PROFILE OR null",
      "url": "Exact URL copied unchanged from input"
    }}
  ]
}}

RULES:
1. Language: `digest_title`, `title`, `bullets`, and non-null `action_hint` MUST be written in clear, natural Vietnamese.
2. Categories: Keep `game_job_hanoi`, `ai_news`, or `tech_breakthrough` aligned with `category_hint` (correct only if obviously miscategorized).
3. Deduplication & Curation: If multiple inputs cover the exact same repo, paper, or job, merge them into one item keeping the best URL. Drop clickbait or low-signal spam, keeping high-signal items from every category present in the input.
4. Priority:
   - "urgent": breaking SDK/engine changes, critical security flaws, or strong Hanoi Unity/Game job openings.
   - "high": top trending repos/papers, major model/tool releases, solid job matches.
   - "normal": useful industry updates.
5. CRITICAL `action_hint` RULE:
   - Populate `action_hint` (max 1 concise Vietnamese sentence) ONLY when the item directly helps or affects the user's profile above (e.g., a repo that speeds up Unity/MCP/AI Agent workflows, a breaking engine/SDK change, a directly usable new free model/tool, or a Hanoi Game Dev job match).
   - For general industry news, funding rounds, M&A, opinion essays, or theoretical papers without practical immediate action, `action_hint` MUST be JSON `null` (never an empty string or "N/A").
6. URL Integrity: Every item's `url` MUST match one of the exact input `url` values verbatim."""


def build_user_prompt(items_payload: list[dict[str, Any]], now_str: str) -> str:
    """Build the user message payload containing pre-filtered candidate items."""
    serialized = json.dumps(items_payload, ensure_ascii=False, separators=(",", ":"))
    return (
        f"Current local timestamp (UTC+7): {now_str}\n"
        f"Total input items: {len(items_payload)}\n"
        f"Summarize into Vietnamese digest JSON:\n{serialized}"
    )
