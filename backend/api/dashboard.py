from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi import APIRouter, Depends, Query, Request

from backend.api.settings import serialize_settings
from backend.config import web_settings
from backend.security.guild import get_authorized_guild

router = APIRouter(prefix="/dashboard", tags=["dashboard"])


async def _count(db, query: str, params: tuple) -> int:
    row = await db.fetchone(query, params)
    return int(row["c"]) if row and row["c"] is not None else 0


def _recent_case(row: Any) -> dict[str, Any]:
    data = dict(row)
    data["id"] = int(data["id"])
    data["case_id"] = data["id"]
    if data.get("guild_id") is not None:
        data["guild_id"] = str(data["guild_id"])
    for key in ("user_id", "moderator_id"):
        data[key] = str(data[key]) if data.get(key) is not None else None
    return data


def _recent_ticket(row: Any) -> dict[str, Any]:
    data = dict(row)
    data["id"] = int(data["id"])
    data["ticket_number"] = int(data.get("ticket_number") or 0)
    for key in ("channel_id", "owner_id", "claimed_by"):
        data[key] = str(data[key]) if data.get(key) is not None else None
    return data


@router.get("/{guild_id}/overview")
async def overview(
    guild_id: int,
    request: Request,
    days: int = Query(7, ge=7, le=30),
    guild=Depends(get_authorized_guild),
):
    db = request.app.state.db
    settings = serialize_settings(await db.get_guild_settings(guild_id))
    now = datetime.now(UTC)

    warnings_count = await _count(db, "SELECT COUNT(*) AS c FROM warnings WHERE guild_id=? AND active=1", (guild_id,))
    cases_count = await _count(db, "SELECT COUNT(*) AS c FROM mod_cases WHERE guild_id=?", (guild_id,))
    tickets_open = await _count(db, "SELECT COUNT(*) AS c FROM tickets WHERE guild_id=? AND status='open'", (guild_id,))
    tickets_total = await _count(db, "SELECT COUNT(*) AS c FROM tickets WHERE guild_id=?", (guild_id,))
    giveaways_active = await _count(
        db,
        "SELECT COUNT(*) AS c FROM giveaways WHERE guild_id=? AND ended=0 AND ends_at > ?",
        (guild_id, now.isoformat()),
    )
    giveaways_total = await _count(db, "SELECT COUNT(*) AS c FROM giveaways WHERE guild_id=?", (guild_id,))
    suggestions_pending = await _count(
        db, "SELECT COUNT(*) AS c FROM suggestions WHERE guild_id=? AND status='pending'", (guild_id,)
    )
    suggestions_total = await _count(db, "SELECT COUNT(*) AS c FROM suggestions WHERE guild_id=?", (guild_id,))
    level_entries = await _count(db, "SELECT COUNT(*) AS c FROM levels WHERE guild_id=?", (guild_id,))
    automod_words = await _count(db, "SELECT COUNT(*) AS c FROM automod_words WHERE guild_id=?", (guild_id,))
    reaction_panels = await _count(
        db, "SELECT COUNT(DISTINCT message_id) AS c FROM reaction_roles WHERE guild_id=? AND role_id=0", (guild_id,)
    )
    autoroles_count = await _count(db, "SELECT COUNT(*) AS c FROM autoroles WHERE guild_id=?", (guild_id,))

    recent_cases = await db.fetchall(
        "SELECT id, id AS case_id, action, user_id, moderator_id, reason, created_at "
        "FROM mod_cases WHERE guild_id=? ORDER BY id DESC LIMIT 8",
        (guild_id,),
    )
    recent_tickets = await db.fetchall(
        "SELECT id, ticket_number, channel_id, owner_id, claimed_by, status, created_at, topic "
        "FROM tickets WHERE guild_id=? ORDER BY id DESC LIMIT 8",
        (guild_id,),
    )

    # Real activity from stored timestamps over the requested window.
    today = datetime.now(UTC).date()
    day_list = [today - timedelta(days=offset) for offset in range(days - 1, -1, -1)]
    day_keys = [d.isoformat() for d in day_list]
    since = day_keys[0]
    case_rows = await db.fetchall(
        "SELECT substr(created_at, 1, 10) AS day, COUNT(*) AS c FROM mod_cases "
        "WHERE guild_id=? AND substr(created_at, 1, 10) >= ? GROUP BY day",
        (guild_id, since),
    )
    ticket_rows = await db.fetchall(
        "SELECT substr(created_at, 1, 10) AS day, COUNT(*) AS c FROM tickets "
        "WHERE guild_id=? AND substr(created_at, 1, 10) >= ? GROUP BY day",
        (guild_id, since),
    )
    suggestion_rows = await db.fetchall(
        "SELECT substr(created_at, 1, 10) AS day, COUNT(*) AS c FROM suggestions "
        "WHERE guild_id=? AND substr(created_at, 1, 10) >= ? GROUP BY day",
        (guild_id, since),
    )
    case_by_day = {str(r["day"]): int(r["c"]) for r in case_rows}
    ticket_by_day = {str(r["day"]): int(r["c"]) for r in ticket_rows}
    suggestion_by_day = {str(r["day"]): int(r["c"]) for r in suggestion_rows}
    activity = [
        {
            "day": day,
            "cases": case_by_day.get(day, 0),
            "tickets": ticket_by_day.get(day, 0),
            "suggestions": suggestion_by_day.get(day, 0),
        }
        for day in day_keys
    ]
    action_rows = await db.fetchall(
        "SELECT action, COUNT(*) AS c FROM mod_cases WHERE guild_id=? GROUP BY action ORDER BY c DESC LIMIT 8",
        (guild_id,),
    )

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
            "owner_id": str(guild.get("owner_id")) if guild.get("owner_id") else None,
            "member_count": guild.get("approximate_member_count"),
            "online_count": guild.get("approximate_presence_count"),
            "channels": len(channels),
            "roles": len(roles),
            "categories": categories,
            "text_channels": text_channels,
            "voice_channels": voice_channels,
            "premium_tier": guild.get("premium_tier", 0),
            "premium_subscription_count": guild.get("premium_subscription_count", 0),
            "description": guild.get("description") or "",
        },
        "app_id": str(web_settings.app_id) if web_settings.app_id else None,
        "bot": request.app.state.runtime.status_payload(),
        "stats": {
            "warnings": warnings_count,
            "mod_cases": cases_count,
            "tickets_open": tickets_open,
            "tickets_total": tickets_total,
            "giveaways_active": giveaways_active,
            "giveaways_total": giveaways_total,
            "suggestions_pending": suggestions_pending,
            "suggestions_total": suggestions_total,
            "level_entries": level_entries,
            "automod_words": automod_words,
            "reaction_panels": reaction_panels,
            "autoroles": autoroles_count,
        },
        "activity": activity,
        "action_breakdown": [{"action": r["action"], "count": int(r["c"])} for r in action_rows],
        "recent_cases": [_recent_case(r) for r in recent_cases],
        "recent_tickets": [_recent_ticket(r) for r in recent_tickets],
        "settings": settings,
    }
