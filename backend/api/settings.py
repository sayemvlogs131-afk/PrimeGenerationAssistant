from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request

from backend.security.deps import require_csrf
from backend.security.guild import get_authorized_guild

router = APIRouter(prefix="/settings", tags=["settings"])

ALLOWED_SETTINGS = {
    "welcome_enabled","welcome_channel_id","welcome_message","farewell_enabled","farewell_channel_id","farewell_message",
    "log_channel_id","modlog_channel_id","message_log_channel_id","member_log_channel_id","server_log_channel_id",
    "ticket_category_id","ticket_log_channel_id","ticket_staff_role_id","ticket_panel_message_id","ticket_panel_channel_id",
    "ticket_counter","ticket_transcript_channel_id","autorole_enabled","level_enabled","level_announce_channel_id",
    "level_cooldown_seconds","level_min_xp","level_max_xp","suggest_channel_id","automod_enabled","automod_spam_enabled",
    "automod_mentions_enabled","automod_invites_enabled","automod_links_enabled","automod_badwords_enabled","automod_caps_enabled",
    "automod_duplicate_enabled","automod_mention_limit","automod_spam_messages","automod_spam_seconds","automod_duplicate_messages",
    "automod_action","raid_protection_enabled"
}

CHANNEL_FIELDS = {
    "welcome_channel_id","farewell_channel_id","log_channel_id","modlog_channel_id","message_log_channel_id","member_log_channel_id","server_log_channel_id",
    "ticket_category_id","ticket_log_channel_id","ticket_panel_channel_id","ticket_transcript_channel_id","level_announce_channel_id","suggest_channel_id"
}
ROLE_FIELDS = {"ticket_staff_role_id"}


@router.get("/{guild_id}")
async def get_settings(guild_id: int, request: Request, guild=Depends(get_authorized_guild)):
    settings = await request.app.state.db.get_guild_settings(guild_id)
    return {"settings": settings, "guild": {"id": str(guild.get("id")), "name": guild.get("name")}}


@router.patch("/{guild_id}")
async def patch_settings(guild_id: int, payload: dict[str, Any], request: Request, guild=Depends(get_authorized_guild), _=Depends(require_csrf)):
    data = payload.get("settings")
    if not isinstance(data, dict):
        raise HTTPException(status_code=400, detail="settings object is required")
    db = request.app.state.db
    updated = {}
    for key, value in data.items():
        if key not in ALLOWED_SETTINGS:
            continue
        if key in CHANNEL_FIELDS or key in ROLE_FIELDS:
            if value in (None, "", 0, "0"):
                value = None
            else:
                try:
                    value = int(value)
                except Exception:
                    raise HTTPException(status_code=400, detail=f"Invalid id for {key}")
        if isinstance(value, bool):
            value = 1 if value else 0
        if isinstance(value, str):
            value = value[:2000]
        await db.set_guild_setting(guild_id, key, value)
        updated[key] = value
    return {"ok": True, "updated": updated, "settings": await db.get_guild_settings(guild_id)}
