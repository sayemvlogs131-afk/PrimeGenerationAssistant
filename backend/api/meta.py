from __future__ import annotations

import time
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request

from backend.config import web_settings
from backend.security.deps import get_session
from backend.security.guild import get_authorized_guild
from backend.security.sessions import Session
from backend.services.webhook_sender import resolve_member_identity

router = APIRouter(prefix="/meta", tags=["meta"])


def _channel_type_name(channel_type: int) -> str:
    return {
        0: "text",
        2: "voice",
        4: "category",
        5: "announcement",
        10: "announcement_thread",
        11: "public_thread",
        12: "private_thread",
        13: "stage",
        15: "forum",
        16: "media",
    }.get(channel_type, "other")


@router.get("/{guild_id}/channels")
async def channels(guild_id: int, request: Request, guild=Depends(get_authorized_guild)):
    chans = await request.app.state.discord.get_guild_channels(guild_id)
    out = []
    for c in chans:
        ctype = int(c.get("type") or 0)
        out.append({
            "id": str(c.get("id")),
            "name": c.get("name"),
            "type": ctype,
            "type_name": _channel_type_name(ctype),
            "position": c.get("position", 0),
            "parent_id": str(c.get("parent_id")) if c.get("parent_id") else None,
        })
    out.sort(key=lambda x: (x.get("type", 0), x.get("position", 0)))
    return {"channels": out}


@router.get("/{guild_id}/me")
async def me(
    guild_id: int,
    request: Request,
    guild=Depends(get_authorized_guild),
    session: Session = Depends(get_session),
):
    """Return the signed-in member's server display name and avatar for previews."""
    username, avatar_url = await resolve_member_identity(request, guild_id, session)
    return {
        "id": str(session.user_id),
        "username": username,
        "avatar_url": avatar_url,
    }


@router.get("/{guild_id}/roles")
async def roles(guild_id: int, request: Request, guild=Depends(get_authorized_guild)):
    role_rows = await request.app.state.discord.get_guild_roles(guild_id)
    out = []
    for r in role_rows:
        out.append({
            "id": str(r.get("id")),
            "name": r.get("name"),
            "position": r.get("position", 0),
            "managed": r.get("managed", False),
            "color": f"#{int(r.get('color') or 0):06x}",
            "permissions": str(r.get("permissions", "0")),
            "hoist": bool(r.get("hoist")),
            "mentionable": bool(r.get("mentionable")),
        })
    out.sort(key=lambda x: x["position"], reverse=True)
    return {"roles": out}


@router.get("/{guild_id}/commands")
async def commands(guild_id: int, request: Request, guild=Depends(get_authorized_guild)):
    """Return the application's registered global slash commands (read-only)."""
    cache: dict[str, Any] = request.app.state.__dict__.setdefault("meta_cache", {})
    cached = cache.get("commands")
    if cached and time.time() - cached[0] < 120:
        return cached[1]
    try:
        app_info = await request.app.state.discord.get_app()
    except HTTPException:
        app_info = {}
    app_id = app_info.get("id") or (web_settings.app_id or None)
    if not app_id:
        raise HTTPException(status_code=503, detail="Application ID is not available")
    try:
        raw = await request.app.state.discord.get_global_commands(int(app_id))
    except HTTPException as exc:
        raise HTTPException(status_code=exc.status_code, detail=f"Could not load slash commands: {exc.detail}")
    type_names = {1: "chat_input", 2: "user", 3: "message", 4: "primary_entry_point"}
    out = []
    for cmd in raw or []:
        options = cmd.get("options") or []
        names = []
        for opt in options[:25]:
            if isinstance(opt, dict) and opt.get("name"):
                names.append(str(opt["name"]))
        out.append({
            "id": str(cmd.get("id")),
            "name": cmd.get("name"),
            "description": cmd.get("description") or "",
            "type": int(cmd.get("type") or 1),
            "type_name": type_names.get(int(cmd.get("type") or 1), "command"),
            "options": names,
            "default_member_permissions": cmd.get("default_member_permissions"),
        })
    out.sort(key=lambda c: (c["type"], c["name"] or ""))
    payload = {
        "application": {
            "id": str(app_id),
            "name": app_info.get("name"),
            "description": app_info.get("description") or "",
            "bot_public": bool(app_info.get("bot_public", True)),
            "verify_key": None,
        },
        "commands": out,
        "count": len(out),
        "fetched_at": time.time(),
    }
    cache["commands"] = (time.time(), payload)
    return payload
