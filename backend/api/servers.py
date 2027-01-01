from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request

from backend.config import web_settings
from backend.security.deps import require_owner
from backend.security.sessions import Session
from backend.services.webhook_sender import guild_icon_url

router = APIRouter(prefix="/servers", tags=["servers"])


def _has_manage_perms(permissions: str | int | None, owner: bool) -> bool:
    if owner:
        return True
    try:
        p = int(permissions or 0)
    except Exception:
        return False
    ADMINISTRATOR = 1 << 3
    MANAGE_GUILD = 1 << 5
    return bool(p & ADMINISTRATOR) or bool(p & MANAGE_GUILD)


def _icon_url(gid: str, icon: str | None) -> str | None:
    return guild_icon_url(gid, icon, 128)


@router.get("")
async def list_servers(request: Request, session: Session = Depends(require_owner)):
    discord = request.app.state.discord
    bot_guilds = await discord.get_bot_guilds()

    # Owner-only mode: persistent sessions do not depend on Discord's expiring
    # user OAuth token, so list the bot's eligible servers directly.
    if web_settings.owner_discord_id and session.user_id == web_settings.owner_discord_id:
        eligible: list[dict[str, Any]] = []
        for g in bot_guilds:
            gid = str(g.get("id"))
            if web_settings.allowed_guild_id and gid != str(web_settings.allowed_guild_id):
                continue
            member_count = g.get("approximate_member_count")
            if member_count is None:
                # /users/@me/guilds does not include member counts; fetch the
                # guild with_counts=true (cached) to fill it in.
                try:
                    full = await discord.get_guild(int(gid))
                    member_count = full.get("approximate_member_count")
                except HTTPException:
                    member_count = None
            eligible.append({
                "id": gid,
                "name": g.get("name"),
                "icon": _icon_url(gid, g.get("icon")),
                "owner": True,
                "permissions": str(g.get("permissions") or "0"),
                "bot_installed": True,
                "bot_connected": True,
                "member_count": member_count,
            })
        eligible.sort(key=lambda x: (x.get("name") or "").lower())
        return {"servers": eligible}

    user_guilds = await discord.get_user_guilds(session.access_token)
    bot_ids = {str(g.get("id")) for g in bot_guilds}

    eligible = []
    for g in user_guilds:
        gid = str(g.get("id"))
        if web_settings.allowed_guild_id and gid != str(web_settings.allowed_guild_id):
            continue
        if gid not in bot_ids:
            continue
        if not _has_manage_perms(g.get("permissions"), bool(g.get("owner"))):
            continue
        eligible.append({
            "id": gid,
            "name": g.get("name"),
            "icon": _icon_url(gid, g.get("icon")),
            "owner": bool(g.get("owner")),
            "permissions": str(g.get("permissions")),
            "bot_installed": True,
            "bot_connected": True,
            "member_count": g.get("approximate_member_count"),
        })
    eligible.sort(key=lambda x: (x.get("name") or "").lower())
    return {"servers": eligible}
