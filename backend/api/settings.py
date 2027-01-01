from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request

from backend.security.deps import require_csrf
from backend.security.guild import get_authorized_guild
from backend.utils.rest_helpers import parse_bool, validate_setting_ids

router = APIRouter(prefix="/settings", tags=["settings"])

ALLOWED_SETTINGS = {
    "welcome_enabled", "welcome_channel_id", "welcome_message", "farewell_enabled", "farewell_channel_id", "farewell_message",
    "log_channel_id", "modlog_channel_id", "message_log_channel_id", "member_log_channel_id", "server_log_channel_id",
    "ticket_category_id", "ticket_log_channel_id", "ticket_staff_role_id", "ticket_panel_channel_id",
    "ticket_counter", "ticket_transcript_channel_id", "autorole_enabled", "level_enabled", "level_announce_channel_id",
    "level_cooldown_seconds", "level_min_xp", "level_max_xp", "suggest_channel_id", "automod_enabled", "automod_spam_enabled",
    "automod_mentions_enabled", "automod_invites_enabled", "automod_links_enabled", "automod_badwords_enabled", "automod_caps_enabled",
    "automod_duplicate_enabled", "automod_mention_limit", "automod_spam_messages", "automod_spam_seconds", "automod_duplicate_messages",
    "automod_action", "raid_protection_enabled", "update_channel_id", "update_last_version",
}

CHANNEL_FIELDS = {
    "welcome_channel_id", "farewell_channel_id", "log_channel_id", "modlog_channel_id", "message_log_channel_id",
    "member_log_channel_id", "server_log_channel_id", "ticket_category_id", "ticket_log_channel_id",
    "ticket_panel_channel_id", "ticket_transcript_channel_id", "level_announce_channel_id", "suggest_channel_id",
    "update_channel_id",
}
ROLE_FIELDS = {"ticket_staff_role_id"}
ID_FIELDS = {"ticket_panel_message_id"}
BOOL_FIELDS = {
    "welcome_enabled", "farewell_enabled", "autorole_enabled", "level_enabled", "automod_enabled", "automod_spam_enabled",
    "automod_mentions_enabled", "automod_invites_enabled", "automod_links_enabled", "automod_badwords_enabled",
    "automod_caps_enabled", "automod_duplicate_enabled", "raid_protection_enabled",
}
TEXT_FIELDS = {"welcome_message", "farewell_message", "update_last_version"}
INT_RANGES: dict[str, tuple[int, int]] = {
    "level_cooldown_seconds": (10, 300),
    "level_min_xp": (1, 100),
    "level_max_xp": (1, 100),
    "automod_mention_limit": (2, 20),
    "automod_spam_messages": (3, 20),
    "automod_spam_seconds": (3, 30),
    "automod_duplicate_messages": (2, 10),
    "ticket_counter": (0, 1_000_000),
}
AUTOMOD_ACTIONS = {"warn", "delete", "timeout"}


def serialize_settings(settings: dict[str, Any] | Any) -> dict[str, Any]:
    """Return settings with Discord IDs as strings so browser JS keeps precision."""
    data = dict(settings or {})
    for key in CHANNEL_FIELDS | ROLE_FIELDS | ID_FIELDS:
        if key in data:
            value = data.get(key)
            try:
                data[key] = str(value) if value not in (None, "", 0, "0") else None
            except Exception:
                data[key] = None
    return data


def normalize_setting_value(key: str, raw: Any) -> Any:
    if key in BOOL_FIELDS:
        return 1 if parse_bool(raw, key) else 0
    if key in CHANNEL_FIELDS or key in ROLE_FIELDS or key in ID_FIELDS or key in INT_RANGES:
        if raw in (None, "", 0, "0") and key not in INT_RANGES:
            return None
        if isinstance(raw, bool):
            raise HTTPException(status_code=400, detail=f"Invalid number for {key}")
        try:
            value = int(raw)
        except Exception:
            raise HTTPException(status_code=400, detail=f"Invalid number for {key}")
        if key in INT_RANGES:
            low, high = INT_RANGES[key]
            if not low <= value <= high:
                raise HTTPException(status_code=400, detail=f"{key} must be between {low} and {high}")
        elif value <= 0:
            return None
        return value
    if key in TEXT_FIELDS:
        if raw is None:
            return None
        return str(raw)[:2000]
    if key == "automod_action":
        value = str(raw or "warn").strip().lower()
        if value not in AUTOMOD_ACTIONS:
            raise HTTPException(status_code=400, detail="automod_action must be warn, delete, or timeout")
        return value
    if isinstance(raw, str):
        return raw[:2000]
    return raw


# Backwards-compatible private alias.
_normalize_value = normalize_setting_value


def _safe_stored_int(value: Any, default: int) -> int:
    try:
        if isinstance(value, bool):
            return default
        return int(value)
    except (TypeError, ValueError):
        return default


async def validate_level_bounds(values: dict[str, Any], current: dict[str, Any]) -> None:
    min_xp = values.get("level_min_xp")
    max_xp = values.get("level_max_xp")
    if min_xp is None and max_xp is None:
        return
    low = int(min_xp) if min_xp is not None else _safe_stored_int(current.get("level_min_xp"), 15)
    high = int(max_xp) if max_xp is not None else _safe_stored_int(current.get("level_max_xp"), 25)
    if low > high:
        raise HTTPException(status_code=400, detail="level_min_xp cannot be greater than level_max_xp")


@router.get("/profile/{guild_id}")
async def get_server_profile(guild_id: int, request: Request, guild=Depends(get_authorized_guild)):
    return {
        "profile": {
            "id": str(guild.get("id")),
            "name": guild.get("name"),
            "description": guild.get("description") or "",
        }
    }


@router.patch("/profile/{guild_id}")
async def patch_server_profile(
    guild_id: int,
    payload: dict[str, Any],
    request: Request,
    guild=Depends(get_authorized_guild),
    _=Depends(require_csrf),
):
    body: dict[str, Any] = {}
    if "name" in payload:
        name = str(payload.get("name") or "").strip()
        if not 2 <= len(name) <= 100:
            raise HTTPException(status_code=400, detail="Server name must be between 2 and 100 characters")
        body["name"] = name
    if "description" in payload:
        description = str(payload.get("description") or "").strip()
        if len(description) > 300:
            raise HTTPException(status_code=400, detail="Server description must be 300 characters or fewer")
        body["description"] = description
    if not body:
        raise HTTPException(status_code=400, detail="No server profile fields to update")
    updated = await request.app.state.discord.patch_guild(guild_id, body, reason="PRIME CONTROL: server profile update")
    return {
        "ok": True,
        "profile": {
            "id": str(updated.get("id")),
            "name": updated.get("name"),
            "description": updated.get("description") or "",
        },
    }


@router.get("/{guild_id}")
async def get_settings(guild_id: int, request: Request, guild=Depends(get_authorized_guild)):
    settings = serialize_settings(await request.app.state.db.get_guild_settings(guild_id))
    return {"settings": settings, "guild": {"id": str(guild.get("id")), "name": guild.get("name")}}


@router.patch("/{guild_id}")
async def patch_settings(guild_id: int, payload: dict[str, Any], request: Request, guild=Depends(get_authorized_guild), _=Depends(require_csrf)):
    data = payload.get("settings")
    if not isinstance(data, dict):
        raise HTTPException(status_code=400, detail="settings object is required")

    cleaned: dict[str, Any] = {}
    for key, raw in data.items():
        if key not in ALLOWED_SETTINGS:
            continue
        cleaned[key] = normalize_setting_value(key, raw)

    if not cleaned:
        raise HTTPException(status_code=400, detail="No valid settings were provided")

    db = request.app.state.db
    current = await db.get_guild_settings(guild_id)
    await validate_level_bounds(cleaned, current)
    await validate_setting_ids(request, guild_id, cleaned, CHANNEL_FIELDS, ROLE_FIELDS)

    # Persist every accepted field atomically so a failure cannot leave a
    # half-applied settings patch behind.
    await db.set_guild_settings(guild_id, cleaned)
    return {
        "ok": True,
        "updated": serialize_settings({k: cleaned[k] for k in cleaned}),
        "settings": serialize_settings(await db.get_guild_settings(guild_id)),
    }
