"""LLM summarization client: Gemini primary (Structured JSON) + Groq/OpenRouter fallback."""

from __future__ import annotations

import json
import logging
import os
import re
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

import httpx
from google import genai
from google.genai import types

from src.models import DigestItem, DigestResponse, RawItem
from src.processor.prefilter import (
    CATEGORY_ORDER,
    build_llm_payload,
    select_balanced_items,
)
from src.processor.prompts import build_system_prompt, build_user_prompt
from src.storage import normalize_url

logger = logging.getLogger(__name__)

_CODE_FENCE_RE = re.compile(r"^```(?:json)?\s*|\s*```$", re.IGNORECASE | re.MULTILINE)
_PRIORITY_RANK = {"urgent": 0, "high": 1, "normal": 2}
_CATEGORY_RANK = {cat: idx for idx, cat in enumerate(CATEGORY_ORDER)}


def split_into_llm_chunks(items: list[RawItem], chunk_limit: int = 60) -> list[list[RawItem]]:
    """Batch items into 1 request when <= 60, or at most 2 balanced chunks when > 60."""
    if not items:
        return []
    if len(items) <= chunk_limit:
        return [list(items)]

    max_total = chunk_limit * 2
    capped = select_balanced_items(items, max_total) if len(items) > max_total else list(items)
    mid = (len(capped) + 1) // 2
    return [capped[:mid], capped[mid:]]


def parse_digest_json(raw_text: str) -> DigestResponse:
    """Parse raw LLM JSON output (tolerating code fences) into DigestResponse."""
    cleaned = _CODE_FENCE_RE.sub("", (raw_text or "").strip()).strip()
    if not cleaned.startswith("{"):
        start = cleaned.find("{")
        end = cleaned.rfind("}")
        if start != -1 and end != -1 and end > start:
            cleaned = cleaned[start : end + 1]

    data = json.loads(cleaned)
    return DigestResponse.model_validate(data)


def _gemini_response_schema() -> types.Schema:
    """Explicit Gemini Structured Output schema with nullable action_hint."""
    item_schema = types.Schema(
        type=types.Type.OBJECT,
        properties={
            "category": types.Schema(
                type=types.Type.STRING,
                enum=["game_job_hanoi", "ai_news", "tech_breakthrough"],
            ),
            "priority": types.Schema(
                type=types.Type.STRING,
                enum=["urgent", "high", "normal"],
            ),
            "title": types.Schema(type=types.Type.STRING),
            "bullets": types.Schema(
                type=types.Type.ARRAY,
                items=types.Schema(type=types.Type.STRING),
            ),
            "action_hint": types.Schema(
                type=types.Type.STRING,
                nullable=True,
            ),
            "url": types.Schema(type=types.Type.STRING),
        },
        required=["category", "priority", "title", "bullets", "action_hint", "url"],
    )
    return types.Schema(
        type=types.Type.OBJECT,
        properties={
            "digest_title": types.Schema(type=types.Type.STRING),
            "items": types.Schema(type=types.Type.ARRAY, items=item_schema),
        },
        required=["digest_title", "items"],
    )


class LLMClient:
    """Multi-provider digest summarizer with Gemini primary and Groq/OpenRouter fallback."""

    GROQ_ENDPOINT = "https://api.groq.com/openai/v1/chat/completions"
    OPENROUTER_ENDPOINT = "https://openrouter.ai/api/v1/chat/completions"

    def __init__(self, timeout: float = 60.0) -> None:
        self.timeout = float(timeout)
        self.gemini_api_key = os.getenv("GEMINI_API_KEY", "").strip()
        self.gemini_model = os.getenv("GEMINI_MODEL", "gemini-3.8-flash").strip() or "gemini-3.8-flash"

        self.groq_api_key = os.getenv("GROQ_API_KEY", "").strip()
        self.groq_model = os.getenv("GROQ_MODEL", "openai/gpt-oss-120b").strip() or "openai/gpt-oss-120b"

        self.openrouter_api_key = os.getenv("OPENROUTER_API_KEY", "").strip()
        self.openrouter_model = (
            os.getenv("OPENROUTER_MODEL", "meta-llama/llama-3.3-70b-instruct:free").strip()
            or "meta-llama/llama-3.3-70b-instruct:free"
        )

    def summarize(
        self,
        items: list[RawItem],
        context_profile: str,
        now: Optional[datetime] = None,
    ) -> DigestResponse:
        """Summarize pre-filtered items into a merged Vietnamese DigestResponse."""
        chunks = split_into_llm_chunks(items, chunk_limit=60)
        if not chunks:
            return DigestResponse(digest_title="Radar 12h", items=[])

        vn_tz = timezone(timedelta(hours=7))
        current = (now or datetime.now(timezone.utc)).astimezone(vn_tz)
        now_str = current.strftime("%Y-%m-%d %H:%M UTC+7")
        system_prompt = build_system_prompt(context_profile)

        merged_title = ""
        merged_items: list[DigestItem] = []
        seen_urls: set[str] = set()

        for idx, chunk in enumerate(chunks, start=1):
            payload = build_llm_payload(chunk)
            user_prompt = build_user_prompt(payload, now_str=now_str)
            logger.info("Sending LLM batch %d/%d (%d items)...", idx, len(chunks), len(chunk))
            chunk_digest = self._call_with_fallback(system_prompt, user_prompt)

            if not merged_title and chunk_digest.digest_title:
                merged_title = chunk_digest.digest_title

            for digest_item in chunk_digest.items:
                norm_url = normalize_url(digest_item.url)
                if not norm_url or norm_url in seen_urls:
                    continue
                seen_urls.add(norm_url)
                merged_items.append(digest_item)

        merged_items.sort(
            key=lambda item: (
                _CATEGORY_RANK.get(item.category, 99),
                _PRIORITY_RANK.get(item.priority, 99),
            )
        )
        default_title = f"Radar 12h - {current.strftime('%d/%m %H:%M')}"
        return DigestResponse(
            digest_title=merged_title or default_title,
            items=merged_items,
        )

    def _call_with_fallback(self, system_prompt: str, user_prompt: str) -> DigestResponse:
        """Attempt Gemini primary, then Groq, then OpenRouter if configured."""
        providers: list[tuple[str, Any]] = []
        if self.gemini_api_key:
            providers.append(("Gemini", lambda: self._call_gemini(system_prompt, user_prompt)))
        if self.groq_api_key:
            providers.append(
                (
                    "Groq",
                    lambda: self._call_openai_compatible(
                        endpoint=self.GROQ_ENDPOINT,
                        api_key=self.groq_api_key,
                        model=self.groq_model,
                        system_prompt=system_prompt,
                        user_prompt=user_prompt,
                    ),
                )
            )
        if self.openrouter_api_key:
            providers.append(
                (
                    "OpenRouter",
                    lambda: self._call_openai_compatible(
                        endpoint=self.OPENROUTER_ENDPOINT,
                        api_key=self.openrouter_api_key,
                        model=self.openrouter_model,
                        system_prompt=system_prompt,
                        user_prompt=user_prompt,
                        extra_headers={
                            "HTTP-Referer": "https://github.com/daily-radar",
                            "X-Title": "daily-radar",
                        },
                    ),
                )
            )

        if not providers:
            raise RuntimeError(
                "No LLM API key configured. Set GEMINI_API_KEY (or GROQ_API_KEY / OPENROUTER_API_KEY) in .env."
            )

        errors: list[str] = []
        for provider_name, caller in providers:
            try:
                raw_text = caller()
                digest = parse_digest_json(raw_text)
                logger.info("LLM response received from %s (%d items).", provider_name, len(digest.items))
                return digest
            except Exception as exc:
                logger.warning("%s failed (%s). Trying fallback if available...", provider_name, exc)
                errors.append(f"{provider_name}: {exc}")

        raise RuntimeError("All configured LLM providers failed: " + " | ".join(errors))

    def _call_gemini(self, system_prompt: str, user_prompt: str) -> str:
        """Invoke Google Gemini API with structured JSON output and transient retry/model fallback."""
        client = genai.Client(
            api_key=self.gemini_api_key,
            http_options=types.HttpOptions(timeout=int(self.timeout * 1000)),
        )
        config = types.GenerateContentConfig(
            system_instruction=system_prompt,
            temperature=0.2,
            response_mime_type="application/json",
            response_schema=_gemini_response_schema(),
        )
        candidate_models = list(
            dict.fromkeys(
                [
                    self.gemini_model,
                    "gemini-3.7-flash",
                    "gemini-4-hydrogen",
                    "gemini-3.1-flash-lite",
                ]
            )
        )
        last_exc: Optional[Exception] = None
        for model_name in candidate_models:
            for attempt in range(2):
                try:
                    response = client.models.generate_content(
                        model=model_name,
                        contents=user_prompt,
                        config=config,
                    )
                    text = getattr(response, "text", None)
                    if not text:
                        raise ValueError(f"Empty response text from Gemini model {model_name}.")
                    if model_name != self.gemini_model:
                        logger.info("Gemini succeeded using backup model '%s'.", model_name)
                    return text
                except Exception as exc:
                    last_exc = exc
                    msg = str(exc)
                    is_transient = ("503" in msg) or ("429" in msg) or ("UNAVAILABLE" in msg)
                    if is_transient and attempt == 0:
                        logger.warning("Gemini model '%s' transient error (%s); retrying in 2s...", model_name, exc)
                        time.sleep(2.0)
                        continue
                    logger.warning("Gemini model '%s' failed (%s); trying next backup model if any.", model_name, exc)
                    break
        assert last_exc is not None
        raise last_exc

    def _call_openai_compatible(
        self,
        endpoint: str,
        api_key: str,
        model: str,
        system_prompt: str,
        user_prompt: str,
        extra_headers: Optional[dict[str, str]] = None,
    ) -> str:
        """Shared OpenAI-compatible JSON chat completion caller for Groq and OpenRouter."""
        headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        }
        if extra_headers:
            headers.update(extra_headers)

        body = {
            "model": model,
            "temperature": 0.2,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        }
        with httpx.Client(timeout=self.timeout) as client:
            response = client.post(endpoint, headers=headers, json=body)
            response.raise_for_status()
            payload = response.json()

        choices = payload.get("choices") or []
        if not choices:
            raise ValueError(f"Empty choices returned by {endpoint}.")
        message = choices[0].get("message") or {}
        content = message.get("content")
        if not content:
            raise ValueError(f"Empty message content returned by {endpoint}.")
        return str(content)
