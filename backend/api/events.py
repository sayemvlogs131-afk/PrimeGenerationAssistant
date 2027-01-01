from __future__ import annotations

import asyncio
import hashlib
import json
import time
from typing import Any

from fastapi import APIRouter, Depends, Request
from fastapi.responses import StreamingResponse

from backend.config import web_settings
from backend.security.deps import require_owner
from backend.security.guild import get_authorized_guild
from backend.security.sessions import Session

router = APIRouter(prefix="/events", tags=["events"])

SSE_STREAM_LIFETIME_SECONDS = 600
SSE_HEARTBEAT_SECONDS = 4
SSE_AUTH_RECHECK_SECONDS = 30

# Every value written to these guild-scoped tables is included in the change
# fingerprint, so in-place updates (claiming a ticket, rerolling winners,
# adding/removing a vote, editing a settings field, etc.) are detected too.
_SIGNATURE_QUERIES: list[tuple[str, str]] = [
    ("guild_settings", "SELECT * FROM guild_settings WHERE guild_id=?"),
    (
        "warnings",
        "SELECT id, guild_id, user_id, moderator_id, reason, created_at, active "
        "FROM warnings WHERE guild_id=? ORDER BY id",
    ),
    (
        "mod_cases",
        "SELECT id, guild_id, user_id, moderator_id, action, reason, created_at, extra "
        "FROM mod_cases WHERE guild_id=? ORDER BY id",
    ),
    (
        "tickets",
        "SELECT id, guild_id, channel_id, owner_id, ticket_number, status, claimed_by, "
        "created_at, closed_at, topic FROM tickets WHERE guild_id=? ORDER BY id",
    ),
    (
        "ticket_members",
        "SELECT tm.ticket_id, tm.user_id FROM ticket_members tm "
        "JOIN tickets t ON t.id = tm.ticket_id WHERE t.guild_id=? "
        "ORDER BY tm.ticket_id, tm.user_id",
    ),
    (
        "giveaways",
        "SELECT id, guild_id, channel_id, message_id, host_id, prize, winners_count, "
        "ends_at, ended, created_at, winner_ids, ended_at "
        "FROM giveaways WHERE guild_id=? ORDER BY id",
    ),
    (
        "giveaway_entries",
        "SELECT ge.giveaway_id, ge.user_id, ge.source, ge.entered_at FROM giveaway_entries ge "
        "JOIN giveaways g ON g.id = ge.giveaway_id WHERE g.guild_id=? "
        "ORDER BY ge.giveaway_id, ge.user_id",
    ),
    (
        "levels",
        "SELECT guild_id, user_id, xp, level, last_xp_at FROM levels "
        "WHERE guild_id=? ORDER BY user_id",
    ),
    (
        "level_rewards",
        "SELECT guild_id, level, role_id FROM level_rewards "
        "WHERE guild_id=? ORDER BY level, role_id",
    ),
    (
        "level_disabled_channels",
        "SELECT guild_id, channel_id FROM level_disabled_channels "
        "WHERE guild_id=? ORDER BY channel_id",
    ),
    (
        "level_disabled_roles",
        "SELECT guild_id, role_id FROM level_disabled_roles "
        "WHERE guild_id=? ORDER BY role_id",
    ),
    (
        "suggestions",
        "SELECT id, guild_id, channel_id, message_id, author_id, content, status, reason, "
        "created_at, reviewed_by, reviewed_at FROM suggestions WHERE guild_id=? ORDER BY id",
    ),
    (
        "suggestion_votes",
        "SELECT sv.suggestion_id, sv.user_id, sv.vote FROM suggestion_votes sv "
        "JOIN suggestions s ON s.id = sv.suggestion_id WHERE s.guild_id=? "
        "ORDER BY sv.suggestion_id, sv.user_id",
    ),
    (
        "autoroles",
        "SELECT guild_id, role_id, bot_only, user_only FROM autoroles "
        "WHERE guild_id=? ORDER BY role_id, bot_only, user_only",
    ),
    (
        "reaction_roles",
        "SELECT id, guild_id, channel_id, message_id, role_id, emoji, label, style, mode, custom_id "
        "FROM reaction_roles WHERE guild_id=? ORDER BY id",
    ),
    (
        "automod_words",
        "SELECT guild_id, word FROM automod_words WHERE guild_id=? ORDER BY word",
    ),
    (
        "automod_whitelist_roles",
        "SELECT guild_id, role_id FROM automod_whitelist_roles WHERE guild_id=? ORDER BY role_id",
    ),
    (
        "automod_whitelist_channels",
        "SELECT guild_id, channel_id FROM automod_whitelist_channels WHERE guild_id=? ORDER BY channel_id",
    ),
    (
        "auto_responses",
        "SELECT guild_id, trigger, response, created_at, updated_at FROM auto_responses "
        "WHERE guild_id=? ORDER BY trigger",
    ),
]


def _encode_rows(rows: list[Any]) -> bytes:
    # ``tuple(row)`` yields values in SELECT order; repr is deterministic for
    # SQLite's scalar types (None/int/float/str/bytes) and much cheaper than
    # JSON encoding on every heartbeat.
    return repr([tuple(row) for row in rows]).encode("utf-8", errors="replace")


async def _signature(db: Any, guild_id: int) -> str:
    """Exact fingerprint of the guild's dashboard-visible shared DB state."""
    digest = hashlib.sha256()
    for name, sql in _SIGNATURE_QUERIES:
        rows = await db.fetchall(sql, (guild_id,))
        digest.update(name.encode("ascii"))
        digest.update(b":")
        digest.update(_encode_rows(rows))
        digest.update(b"\n")
    return digest.hexdigest()


@router.get("/{guild_id}/changes")
async def changes(guild_id: int, request: Request, guild=Depends(get_authorized_guild)):
    signature = await _signature(request.app.state.db, guild_id)
    return {"signature": signature, "checked_at": int(time.time())}


@router.get("/{guild_id}/stream")
async def stream(
    guild_id: int,
    request: Request,
    guild=Depends(get_authorized_guild),
    session: Session = Depends(require_owner),
):
    """Server-Sent Events stream. Emits ``update`` whenever shared DB data changes."""
    db = request.app.state.db
    sessions = request.app.state.sessions
    session_cookie = request.cookies.get("pc_session")

    async def session_is_valid() -> bool:
        current = await sessions.get(session_cookie)
        if current is None:
            return False
        if current.session_id != session.session_id or current.user_id != session.user_id:
            return False
        owner_id = web_settings.owner_discord_id
        return bool(owner_id) and current.user_id == owner_id

    async def event_generator():
        started = time.monotonic()
        last_auth_check = started
        yield "retry: 5000\nevent: ready\ndata: {}\n\n"
        try:
            last = await _signature(db, guild_id)
        except Exception:
            return
        # Limit stream life so sessions/permissions are revalidated periodically
        # even if the client stays connected indefinitely.
        while time.monotonic() - started < SSE_STREAM_LIFETIME_SECONDS:
            if await request.is_disconnected():
                break
            await asyncio.sleep(SSE_HEARTBEAT_SECONDS)
            if await request.is_disconnected():
                break
            now = time.monotonic()
            if now - started >= SSE_STREAM_LIFETIME_SECONDS:
                break
            if now - last_auth_check >= SSE_AUTH_RECHECK_SECONDS:
                try:
                    if not await session_is_valid():
                        break
                except Exception:
                    break
                last_auth_check = now
            try:
                current = await _signature(db, guild_id)
            except Exception:
                break
            if current != last:
                last = current
                yield f"event: update\ndata: {json.dumps({'signature': current})}\n\n"
            else:
                yield ": keep-alive\n\n"

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache, no-store",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
