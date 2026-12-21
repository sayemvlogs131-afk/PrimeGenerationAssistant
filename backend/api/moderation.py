from __future__ import annotations

from typing import Any
from datetime import datetime, timedelta, UTC

from fastapi import APIRouter, Depends, HTTPException, Request

from backend.security.deps import require_csrf
from backend.security.guild import get_authorized_guild

router = APIRouter(prefix="/moderation", tags=["moderation"])


@router.get("/{guild_id}/cases")
async def mod_cases(guild_id: int, request: Request, limit: int = 50, guild=Depends(get_authorized_guild)):
    limit = max(1, min(200, limit))
    rows = await request.app.state.db.fetchall(
        "SELECT * FROM mod_cases WHERE guild_id=? ORDER BY case_id DESC LIMIT ?",
        (guild_id, limit),
    )
    return {"cases": [dict(r) for r in rows]}


@router.get("/{guild_id}/warnings/{user_id}")
async def warnings(guild_id: int, user_id: int, request: Request, guild=Depends(get_authorized_guild)):
    rows = await request.app.state.db.get_warnings(guild_id, user_id)
    return {"warnings": [dict(r) for r in rows]}


@router.post("/{guild_id}/action")
async def moderation_action(guild_id: int, payload: dict[str, Any], request: Request, guild=Depends(get_authorized_guild), _=Depends(require_csrf)):
    action = str(payload.get("action") or "").lower()
    user_id = int(payload.get("user_id") or 0)
    reason = str(payload.get("reason") or "No reason provided")[:512]
    if not user_id:
        raise HTTPException(status_code=400, detail="user_id is required")

    db = request.app.state.db
    api = request.app.state.discord
    bot_id = int((request.app.state.runtime.bot_user or {}).get("id") or 0)

    try:
        if action == "kick":
            await api.kick_member(guild_id, user_id, reason=f"PRIME CONTROL: {reason}")
        elif action == "ban":
            delete_seconds = int(payload.get("delete_seconds") or 0)
            await api.ban_member(guild_id, user_id, reason=f"PRIME CONTROL: {reason}", delete_seconds=delete_seconds)
        elif action == "unban":
            await api.unban_member(guild_id, user_id, reason=f"PRIME CONTROL: {reason}")
        elif action == "timeout":
            minutes = max(1, min(40320, int(payload.get("minutes") or 10)))
            until = (datetime.now(UTC) + timedelta(minutes=minutes)).isoformat()
            await api.patch_member(guild_id, user_id, {"communication_disabled_until": until}, reason=f"PRIME CONTROL: {reason}")
        elif action == "untimeout":
            await api.patch_member(guild_id, user_id, {"communication_disabled_until": None}, reason=f"PRIME CONTROL: {reason}")
        elif action == "warn":
            await db.add_warning(guild_id, user_id, bot_id, reason)
        else:
            raise HTTPException(status_code=400, detail="Unsupported action")
    except HTTPException:
        raise
    except Exception as e:
        detail = getattr(e, "detail", None) or str(e)
        raise HTTPException(status_code=400, detail=f"Action failed: {detail}")

    action_name = {"untimeout": "untimeout", "timeout": "timeout"}.get(action, action)
    case_id = await db.add_mod_case(guild_id, action_name, user_id, bot_id, reason)
    return {"ok": True, "case_id": case_id, "action": action_name}
