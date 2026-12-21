from __future__ import annotations

import re
from datetime import timedelta

DURATION_RE = re.compile(r"^\s*(?:(\d+)\s*d)?\s*(?:(\d+)\s*h)?\s*(?:(\d+)\s*m)?\s*(?:(\d+)\s*s)?\s*$", re.IGNORECASE)


def parse_duration(text: str) -> timedelta | None:
    if not text:
        return None
    text = text.strip().lower()
    if text.isdigit():
        # treat bare numbers as minutes
        minutes = int(text)
        return timedelta(minutes=minutes) if minutes > 0 else None
    m = DURATION_RE.match(text)
    if not m:
        return None
    days, hours, minutes, seconds = (int(x) if x else 0 for x in m.groups())
    total = timedelta(days=days, hours=hours, minutes=minutes, seconds=seconds)
    if total.total_seconds() <= 0:
        return None
    return total


def format_timedelta(td: timedelta) -> str:
    seconds = int(td.total_seconds())
    if seconds <= 0:
        return "0s"
    parts = []
    days, rem = divmod(seconds, 86400)
    hours, rem = divmod(rem, 3600)
    minutes, secs = divmod(rem, 60)
    if days:
        parts.append(f"{days}d")
    if hours:
        parts.append(f"{hours}h")
    if minutes:
        parts.append(f"{minutes}m")
    if secs:
        parts.append(f"{secs}s")
    return " ".join(parts)


def clamp(n: int, lo: int, hi: int) -> int:
    return max(lo, min(hi, n))


def safe_filename(name: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "_", name).strip("._")
    return cleaned or "file"


def shorten(text: str, limit: int = 1024) -> str:
    if len(text) <= limit:
        return text
    return text[: limit - 3] + "..."
