from __future__ import annotations

import logging
from datetime import UTC, datetime
from typing import Any

from backend.services.webhook_sender import build_avatar_url
from database.database import Database

log = logging.getLogger("prime-control.bot")


class RuntimeState:
    """Shared runtime state for PRIME CONTROL.

    Uses Discord REST + the shared SQLite DB. This avoids running a second
    Discord Gateway connection with the same bot token.
    """

    def __init__(self, db: Database):
        self.db = db
        self.start_time = datetime.now(UTC)
        self.bot_user: dict[str, Any] | None = None
        self.connected = False

    def mark_connected(self, me: dict[str, Any] | None):
        self.bot_user = me
        self.connected = bool(me)

    def status_payload(self) -> dict[str, Any]:
        u = self.bot_user
        avatar = None
        if u and u.get("id") and u.get("avatar"):
            avatar = build_avatar_url(int(u["id"]), str(u["avatar"]))
        return {
            "connected": self.connected,
            "user": ({"id": str(u.get("id")), "name": u.get("username"), "avatar": avatar} if u else None),
            "latency_ms": None,
            "uptime_seconds": int((datetime.now(UTC) - self.start_time).total_seconds()),
        }

    @property
    def bot_user_id(self) -> int | None:
        if self.bot_user and self.bot_user.get("id"):
            try:
                return int(self.bot_user["id"])
            except Exception:
                return None
        return None


state: RuntimeState | None = None


def get_state() -> RuntimeState:
    if state is None:
        raise RuntimeError("Runtime state not initialized")
    return state


def get_db() -> Database:
    return get_state().db
