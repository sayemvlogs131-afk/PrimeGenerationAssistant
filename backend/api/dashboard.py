from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request

from backend.config import web_settings
from backend.security.guild import get_authorized_guild

router = APIRouter(prefix="/dashboard", tags=["dashboard"])


@router.get("/{guild_id}/overview")
async def overview(guild_id: int, request: Request, guild=Depends(get_authorized_guild)):
    db = request.app.state.db
    settings = await db.get_guild_settings(guild_id)

    warnings = await db.fetchall("SELECT COUNT(*) as c FROM warnings WHERE guild_id=?", (guild_id,))
    cases = await db.fetchall("SELECT COUNT(*) as c FROM mod_cases WHERE guild_id=?", (guild_id,))
    tickets_open = await db.fetchall("SELECT COUNT(*) as c FROM tickets WHERE guild_id=? AND status='open'", (guild_id,))
    tickets_total = await db.fetchall("SELECT COUNT(*) as c FROM tickets WHERE guild_id=?", (guild_id,))
    giveaways_active = await db.fetchall("SELECT COUNT(*) as c FROM giveaways WHERE guild_id=? AND ended=0", (guild_id,))
    suggestions_pending = await db.fetchall("SELECT COUNT(*) as c FROM suggestions WHERE guild_id=? AND status='pending'", (guild_id,))

    recent_cases = await db.fetchall("SELECT case_id, action, user_id, moderator_id, reason, created_at FROM mod_cases WHERE guild_id=? ORDER BY case_id DESC LIMIT 8", (guild_id,))
    recent_tickets = await db.fetchall("SELECT ticket_number, channel_id, user_id, status, created_at, topic FROM tickets WHERE guild_id=? ORDER BY id DESC LIMIT 8", (guild_id,))

    # guild comes from Discord REST (dict)
    channels = await request.app.state.discord.get_guild_channels(guild_id)
    roles = await request.app.state.discord.get_guild_roles(guild_id)
    text_channels = sum(1 for c in channels if c.get("type") in (0, 5))
    voice_channels = sum(1 for c in channels if c.get("type") in (2, 13))
    categories = sum(1 for c in channels if c.get("type") == 4)

    icon = guild.get("icon")
    icon_url = f"https://cdn.discordapp.com/icons/{guild_id}/{icon}.png?size=128" if icon else None

    return {
        "guild": {
            "id": str(guild.get("id")),
            "name": guild.get("name"),
            "icon": icon_url,
            "member_count": guild.get("approximate_member_count"),
            "channels": len(channels),
            "roles": len(roles),
            "categories": categories,
            "text_channels": text_channels,
            "voice_channels": voice_channels,
            "premium_tier": guild.get("premium_tier", 0),
            "premium_subscription_count": guild.get("premium_subscription_count", 0),
        },
        "app_id": str(web_settings.app_id) if web_settings.app_id else None,
        "bot": request.app.state.runtime.status_payload(),
        "stats": {
            "warnings": int(warnings[0]["c"]) if warnings else 0,
            "mod_cases": int(cases[0]["c"]) if cases else 0,
            "tickets_open": int(tickets_open[0]["c"]) if tickets_open else 0,
            "tickets_total": int(tickets_total[0]["c"]) if tickets_total else 0,
            "giveaways_active": int(giveaways_active[0]["c"]) if giveaways_active else 0,
            "suggestions_pending": int(suggestions_pending[0]["c"]) if suggestions_pending else 0,
        },
        "recent_cases": [dict(r) for r in recent_cases],
        "recent_tickets": [dict(r) for r in recent_tickets],
        "settings": settings,
    }
