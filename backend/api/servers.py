from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Request

from backend.config import web_settings
from backend.security.deps import require_owner
from backend.security.sessions import Session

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


@router.get("")
async def list_servers(request: Request, session: Session = Depends(require_owner)):
    user_guilds = await request.app.state.discord.get_user_guilds(session.access_token)
    bot_guilds = await request.app.state.discord.get_bot_guilds()
    bot_ids = {str(g.get("id")) for g in bot_guilds}

    eligible: list[dict[str, Any]] = []
    for g in user_guilds:
        gid = str(g.get("id"))
        if web_settings.allowed_guild_id and gid != str(web_settings.allowed_guild_id):
            continue
        if gid not in bot_ids:
            continue
        if not _has_manage_perms(g.get("permissions"), bool(g.get("owner"))):
            continue
        icon = g.get("icon")
        icon_url = f"https://cdn.discordapp.com/icons/{gid}/{icon}.png?size=128" if icon else None
        eligible.append({
            "id": gid,
            "name": g.get("name"),
            "icon": icon_url,
            "owner": bool(g.get("owner")),
            "permissions": str(g.get("permissions")),
            "bot_installed": True,
            "bot_connected": True,
            "member_count": g.get("approximate_member_count"),
        })
    eligible.sort(key=lambda x: (x.get("name") or "").lower())
    return {"servers": eligible}
