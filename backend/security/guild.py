from __future__ import annotations

import time

from fastapi import Depends, HTTPException, Request

from backend.config import web_settings
from backend.security.deps import require_owner
from backend.security.sessions import Session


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


async def _verify_user_guild_access(request: Request, session: Session, guild_id: int) -> bool:
    """Check the OAuth user still has Manage Server access to the guild.

    Results are cached briefly per (session, guild) so ordinary dashboard API
    calls do not hit Discord's user-guild endpoint every time.
    """
    # Owner-only deployments should not be logged out when Discord's OAuth
    # access token expires; the persistent session already verified the owner.
    if web_settings.owner_discord_id and session.user_id == web_settings.owner_discord_id:
        return True
    cache: dict[tuple[str, int], tuple[float, bool]] = request.app.state.__dict__.setdefault("guild_perm_cache", {})
    key = (session.session_id, guild_id)
    now = time.time()
    cached = cache.get(key)
    if cached and now - cached[0] < 60:
        return cached[1]
    try:
        guilds = await request.app.state.discord.get_user_guilds(session.access_token)
    except HTTPException as exc:
        if exc.status_code in (400, 401, 403):
            raise HTTPException(status_code=401, detail="Discord authorization expired. Please sign in again.")
        # Keep working briefly with the last known good permission if Discord
        # is temporarily rate-limiting or unavailable.
        if cached is not None and exc.status_code in (429, 500, 502, 503, 504):
            return cached[1]
        raise
    allowed = False
    for g in guilds or []:
        if str(g.get("id")) == str(guild_id):
            allowed = _has_manage_perms(g.get("permissions"), bool(g.get("owner")))
            break
    cache[key] = (now, allowed)
    return allowed


async def get_authorized_guild(
    guild_id: int,
    request: Request,
    session: Session = Depends(require_owner),
) -> dict:
    """Validate owner + allowed guild + OAuth Manage Server permission + bot installed."""
    if web_settings.allowed_guild_id and guild_id != web_settings.allowed_guild_id:
        raise HTTPException(status_code=403, detail="This server is not allowed for PRIME CONTROL")
    if not await _verify_user_guild_access(request, session, guild_id):
        raise HTTPException(status_code=403, detail="You do not have Manage Server permission for this server")
    try:
        guild = await request.app.state.discord.get_guild(guild_id)
    except HTTPException as e:
        if e.status_code in (403, 404):
            raise HTTPException(status_code=404, detail="Bot is not installed or not accessible in this server")
        raise
    return guild
