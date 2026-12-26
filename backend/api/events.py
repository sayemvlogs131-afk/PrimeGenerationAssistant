from __future__ import annotations

import asyncio
import json
import time

from fastapi import APIRouter, Depends, Request
from fastapi.responses import StreamingResponse

from backend.security.guild import get_authorized_guild

router = APIRouter(prefix="/events", tags=["events"])


async def _signature(db, guild_id: int) -> str:
    """A compact, cheap fingerprint of guild data used to detect changes."""
    parts: list[tuple[str, tuple]] = [
        ("COALESCE((SELECT updated_at FROM guild_settings WHERE guild_id=?), '')", (guild_id,)),
        ("(SELECT COUNT(*) FROM warnings WHERE guild_id=?)", (guild_id,)),
        ("(SELECT COUNT(*) FROM warnings WHERE guild_id=? AND active=1)", (guild_id,)),
        ("(SELECT COUNT(*) FROM mod_cases WHERE guild_id=?)", (guild_id,)),
        ("COALESCE((SELECT MAX(id) FROM mod_cases WHERE guild_id=?), 0)", (guild_id,)),
        ("(SELECT COUNT(*) FROM tickets WHERE guild_id=?)", (guild_id,)),
        ("(SELECT COUNT(*) FROM tickets WHERE guild_id=? AND status='open')", (guild_id,)),
        ("COALESCE((SELECT MAX(id) FROM tickets WHERE guild_id=?), 0)", (guild_id,)),
        ("COALESCE((SELECT MAX(closed_at) FROM tickets WHERE guild_id=?), '')", (guild_id,)),
        ("(SELECT COUNT(*) FROM giveaways WHERE guild_id=?)", (guild_id,)),
        ("(SELECT COUNT(*) FROM giveaways WHERE guild_id=? AND ended=1)", (guild_id,)),
        ("COALESCE((SELECT MAX(id) FROM giveaways WHERE guild_id=?), 0)", (guild_id,)),
        ("(SELECT COUNT(*) FROM giveaway_entries e JOIN giveaways g ON g.id=e.giveaway_id WHERE g.guild_id=?)", (guild_id,)),
        ("(SELECT COUNT(*) FROM levels WHERE guild_id=?)", (guild_id,)),
        ("COALESCE((SELECT MAX(last_xp_at) FROM levels WHERE guild_id=?), '')", (guild_id,)),
        ("(SELECT COUNT(*) FROM level_rewards WHERE guild_id=?)", (guild_id,)),
        ("(SELECT COUNT(*) FROM level_disabled_channels WHERE guild_id=?)", (guild_id,)),
        ("(SELECT COUNT(*) FROM level_disabled_roles WHERE guild_id=?)", (guild_id,)),
        ("(SELECT COUNT(*) FROM suggestions WHERE guild_id=?)", (guild_id,)),
        ("(SELECT COUNT(*) FROM suggestions WHERE guild_id=? AND status='pending')", (guild_id,)),
        ("(SELECT COUNT(*) FROM suggestions WHERE guild_id=? AND status='approved')", (guild_id,)),
        ("(SELECT COUNT(*) FROM suggestions WHERE guild_id=? AND status='denied')", (guild_id,)),
        ("(SELECT COUNT(*) FROM suggestions WHERE guild_id=? AND status='considered')", (guild_id,)),
        ("(SELECT COUNT(*) FROM reaction_roles WHERE guild_id=?)", (guild_id,)),
        ("(SELECT COUNT(*) FROM autoroles WHERE guild_id=?)", (guild_id,)),
        ("(SELECT COUNT(*) FROM automod_words WHERE guild_id=?)", (guild_id,)),
        ("(SELECT COUNT(*) FROM automod_whitelist_roles WHERE guild_id=?)", (guild_id,)),
        ("(SELECT COUNT(*) FROM automod_whitelist_channels WHERE guild_id=?)", (guild_id,)),
        ("(SELECT COUNT(*) FROM auto_responses WHERE guild_id=?)", (guild_id,)),
        ("COALESCE((SELECT MAX(updated_at) FROM auto_responses WHERE guild_id=?), '')", (guild_id,)),
    ]
    sql = "SELECT " + ", ".join(f"{expr} AS c{i}" for i, (expr, _) in enumerate(parts))
    params = tuple(p for _, ps in parts for p in ps)
    row = await db.fetchone(sql, params)
    if row is None:
        return ""
    return "|".join(str(row[i]) for i in range(len(parts)))


@router.get("/{guild_id}/changes")
async def changes(guild_id: int, request: Request, guild=Depends(get_authorized_guild)):
    signature = await _signature(request.app.state.db, guild_id)
    return {"signature": signature, "checked_at": int(time.time())}


@router.get("/{guild_id}/stream")
async def stream(guild_id: int, request: Request, guild=Depends(get_authorized_guild)):
    """Server-Sent Events stream. Emits ``update`` whenever shared DB data changes."""
    db = request.app.state.db

    async def event_generator():
        last: str | None = None
        started = time.monotonic()
        yield "retry: 5000\nevent: ready\ndata: {}\n\n"
        try:
            last = await _signature(db, guild_id)
        except Exception:
            return
        # Limit stream life so expired sessions are revalidated periodically.
        while time.monotonic() - started < 600:
            if await request.is_disconnected():
                break
            await asyncio.sleep(4)
            if await request.is_disconnected():
                break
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
