from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request

from backend.config import web_settings
from backend.security.deps import require_csrf
from backend.security.guild import get_authorized_guild
from backend.services.webhook_sender import build_avatar_url
from backend.utils.rest_helpers import assert_member_role_editable, assert_role_manageable, parse_id

router = APIRouter(prefix="/members", tags=["members"])


def _member_row(m: dict[str, Any]) -> dict[str, Any]:
    user = m.get("user") or {}
    avatar = user.get("avatar")
    uid = user.get("id")
    avatar_url = None
    if avatar and uid:
        try:
            avatar_url = build_avatar_url(int(uid), str(avatar))
        except (TypeError, ValueError):
            avatar_url = None
    return {
        "id": str(uid),
        "username": user.get("username"),
        "global_name": user.get("global_name"),
        "display_name": m.get("nick") or user.get("global_name") or user.get("username"),
        "nick": m.get("nick"),
        "bot": bool(user.get("bot")),
        "avatar": avatar_url,
        "joined_at": m.get("joined_at"),
        "communication_disabled_until": m.get("communication_disabled_until"),
        "roles": [str(r) for r in (m.get("roles") or [])],
    }


def _case_row(row: Any) -> dict[str, Any]:
    data = dict(row)
    data["id"] = int(data["id"])
    data["case_id"] = data["id"]
    data["guild_id"] = str(data["guild_id"])
    for key in ("user_id", "moderator_id"):
        data[key] = str(data[key]) if data.get(key) is not None else None
    return data


def _warning_row(row: Any) -> dict[str, Any]:
    data = dict(row)
    data["id"] = int(data["id"])
    data["guild_id"] = str(data["guild_id"])
    for key in ("user_id", "moderator_id"):
        data[key] = str(data[key]) if data.get(key) is not None else None
    data["active"] = int(data.get("active") or 0)
    return data


@router.get("/{guild_id}")
async def list_members(guild_id: int, request: Request, q: str = "", limit: int = 50, guild=Depends(get_authorized_guild)):
    limit = max(1, min(100, limit))
    q = (q or "").strip().lower()
    members = await request.app.state.discord.get_all_members(guild_id)
    rows = [_member_row(m) for m in members]
    if q:
        rows = [
            r for r in rows
            if q in (r.get("username") or "").lower()
            or q in (r.get("display_name") or "").lower()
            or q in (r.get("global_name") or "").lower()
            or q == r.get("id")
        ]
    rows.sort(key=lambda r: (r.get("display_name") or "").lower())
    return {"members": rows[:limit], "total": len(rows)}


@router.get("/{guild_id}/{user_id}")
async def get_member(guild_id: int, user_id: int, request: Request, guild=Depends(get_authorized_guild)):
    try:
        m = await request.app.state.discord.get_member(guild_id, user_id)
    except HTTPException as exc:
        if exc.status_code == 404:
            raise HTTPException(status_code=404, detail="Member not found") from exc
        raise
    warnings = await request.app.state.db.get_warnings(guild_id, user_id)
    cases = await request.app.state.db.fetchall(
        "SELECT * FROM mod_cases WHERE guild_id=? AND user_id=? ORDER BY id DESC LIMIT 20",
        (guild_id, user_id),
    )
    return {
        "member": _member_row(m),
        "warnings": [_warning_row(r) for r in warnings],
        "cases": [_case_row(r) for r in cases],
    }


@router.post("/{guild_id}/{user_id}/role")
async def change_role(
    guild_id: int,
    user_id: int,
    payload: dict[str, Any],
    request: Request,
    guild=Depends(get_authorized_guild),
    _=Depends(require_csrf),
):
    role_id = parse_id(payload.get("role_id"), "role_id")
    action = str(payload.get("action") or "add").lower()
    if action not in {"add", "remove"}:
        raise HTTPException(status_code=400, detail="action must be add or remove")

    await assert_role_manageable(request, guild_id, role_id)
    if user_id == int((request.app.state.runtime.bot_user or {}).get("id") or 0):
        raise HTTPException(status_code=403, detail="Cannot change the bot's own roles")
    if user_id == web_settings.owner_discord_id and action == "remove":
        raise HTTPException(status_code=403, detail="Cannot remove roles from the dashboard owner")
    guild_owner_id = str(guild.get("owner_id") or "")
    if guild_owner_id and str(user_id) == guild_owner_id:
        raise HTTPException(status_code=403, detail="Cannot change the server owner's roles")
    await assert_member_role_editable(request, guild_id, user_id)

    try:
        if action == "remove":
            await request.app.state.discord.remove_role(
                guild_id, user_id, role_id, reason="PRIME CONTROL: role remove"
            )
        else:
            await request.app.state.discord.add_role(
                guild_id, user_id, role_id, reason="PRIME CONTROL: role add"
            )
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=400, detail=getattr(e, "detail", str(e)))
    return {"ok": True, "action": action, "role_id": str(role_id), "user_id": str(user_id)}
