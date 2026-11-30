"""Core package initialization and Windows UTF-8 runtime helpers."""

from __future__ import annotations

import os
import sys

# Ensure UTF-8 mode on Windows before subprocesses or file I/O run.
os.environ.setdefault("PYTHONUTF8", "1")
os.environ.setdefault("PYTHONIOENCODING", "utf-8")


def configure_utf8_stdio() -> None:
    """Reconfigure standard streams to UTF-8 on Windows consoles when supported."""
    for stream_name in ("stdout", "stderr"):
        stream = getattr(sys, stream_name, None)
        if stream is not None and hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except (OSError, ValueError):
                # Some wrapped test/IDE streams cannot be reconfigured safely.
                pass


configure_utf8_stdio()
