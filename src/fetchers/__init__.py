"""Source fetcher package exposing the fetcher registry."""

from src.fetchers.base import BaseFetcher
from src.fetchers.registry import fetch_all_sources, get_fetcher

__all__ = ["BaseFetcher", "fetch_all_sources", "get_fetcher"]
