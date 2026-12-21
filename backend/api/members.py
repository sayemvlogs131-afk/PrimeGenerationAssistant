from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request

from backend.security.deps import require_csrf
from backend.security.guild import get_authorized_guild

router = APIRouter(prefix="/members", tags=["members"])


def _member_row(m: dict[str, Any]) -> dict[str, Any]:
    user = m.get("user") or {}
    avatar = user.get("avatar")
    uid = user.get("id")
    avatar_url = f"https://cdn.discordapp.com/avatars/{uid}/{avatar}.png?size=128" if avatar and uid else None
    return {
        "id": str(uid),
        "username": user.get("username"),
        "global_name": user.get("global_name"),
        "display_name": m.get("nick") or user.get("global_name") or user.get("username"),
        "nick": m.get("nick"),
        "bot": bool(user.get("bot")),
        "avatar": avatar_url,
        "joined_at": m.get("joined_at"),
        "roles": [str(r) for r in (m.get("roles") or [])],
    }


@router.get("/{guild_id}")
async def list_members(guild_id: int, request: Request, q: str = "", limit: int = 50, guild=Depends(get_authorized_guild)):
    limit = max(1, min(100, limit))
    q = (q or "").strip().lower()
    # REST list (max 1000 per call). For this bot's server this is fine.
    members = await request.app.state.discord.get_members(guild_id, limit=1000)
    rows = [_member_row(m) for m in members]
    if q:
        rows = [r for r in rows if q in (r.get("username") or "").lower() or q in (r.get("display_name") or "").lower() or q == r.get("id")]
    rows.sort(key=lambda r: (r.get("display_name") or "").lower())
    return {"members": rows[:limit], "total": len(rows)}


@router.get("/{guild_id}/{user_id}")
async def get_member(guild_id: int, user_id: int, request: Request, guild=Depends(get_authorized_guild)):
    try:
        m = await request.app.state.discord.get_member(guild_id, user_id)
    except Exception:
        raise HTTPException(status_code=404, detail="Member not found")
    warnings = await request.app.state.db.get_warnings(guild_id, user_id)
    cases = await request.app.state.db.fetchall(
        "SELECT * FROM mod_cases WHERE guild_id=? AND user_id=? ORDER BY case_id DESC LIMIT 20",
        (guild_id, user_id),
    )
    return {"member": _member_row(m), "warnings": [dict(r) for r in warnings], "cases": [dict(r) for r in cases]}


@router.post("/{guild_id}/{user_id}/role")
async def change_role(guild_id: int, user_id: int, payload: dict[str, Any], request: Request, guild=Depends(get_authorized_guild), _=Depends(require_csrf)):
    role_id = int(payload.get("role_id") or 0)
    action = str(payload.get("action") or "add")
    if not role_id:
        raise HTTPException(status_code=400, detail="role_id is required")
    try:
        if action == "remove":
            await request.app.state.discord.remove_role(guild_id, user_id, role_id, reason="PRIME CONTROL: role remove")
        else:
            await request.app.state.discord.add_role(guild_id, user_id, role_id, reason="PRIME CONTROL: role add")
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=400, detail=getattr(e, "detail", str(e)))
    return {"ok": True}
