"""Processor package for pre-filtering, prompt construction, and LLM summarization."""

from src.processor.llm_client import LLMClient, parse_digest_json, split_into_llm_chunks
from src.processor.prefilter import (
    build_llm_payload,
    prefilter_items,
    select_balanced_items,
    truncate_summary,
)
from src.processor.prompts import build_system_prompt, build_user_prompt, load_context_profile

__all__ = [
    "LLMClient",
    "build_llm_payload",
    "build_system_prompt",
    "build_user_prompt",
    "load_context_profile",
    "parse_digest_json",
    "prefilter_items",
    "select_balanced_items",
    "split_into_llm_chunks",
    "truncate_summary",
]
