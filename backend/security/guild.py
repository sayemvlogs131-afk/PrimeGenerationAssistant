from __future__ import annotations

from fastapi import Depends, HTTPException, Request

from backend.config import web_settings
from backend.security.deps import require_owner
from backend.security.sessions import Session


async def get_authorized_guild(guild_id: int, request: Request, session: Session = Depends(require_owner)) -> dict:
    """Validate owner + allowed guild + bot installed. Returns guild dict from Discord API."""
    if web_settings.allowed_guild_id and guild_id != web_settings.allowed_guild_id:
        raise HTTPException(status_code=403, detail="This server is not allowed for PRIME CONTROL")
    # Verify bot is in guild
    try:
        guild = await request.app.state.discord.get_guild(guild_id)
    except HTTPException as e:
        if e.status_code in (403, 404):
            raise HTTPException(status_code=404, detail="Bot is not installed or not accessible in this server")
        raise
    return guild
