from __future__ import annotations

from typing import Any

from fastapi import HTTPException, Request

# Discord permission bit values used for channel overwrites.
PERM_VIEW_CHANNEL = 1 << 10
PERM_SEND_MESSAGES = 1 << 11
PERM_EMBED_LINKS = 1 << 14
PERM_ATTACH_FILES = 1 << 15
PERM_READ_MESSAGE_HISTORY = 1 << 16

TEXT_CHANNEL_TYPES = {0, 5, 10, 11, 12}  # text, announcement, thread variants
VOICE_CHANNEL_TYPES = {2, 13}
CATEGORY_TYPE = 4

_TRUE_VALUES = {"1", "true", "yes", "on"}
_FALSE_VALUES = {"0", "false", "no", "off"}


_MAX_SQLITE_INT = 9_223_372_036_854_775_807


def parse_id(value: Any, field: str = "id") -> int:
    if isinstance(value, bool):
        raise HTTPException(status_code=400, detail=f"Invalid {field}")
    try:
        parsed = int(str(value).strip())
        if parsed <= 0 or parsed > _MAX_SQLITE_INT:
            raise ValueError
        return parsed
    except Exception:
        raise HTTPException(status_code=400, detail=f"Invalid {field}")


def parse_bool(value: Any, field: str = "value") -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, int) and value in (0, 1):
        return bool(value)
    if isinstance(value, str):
        lowered = value.strip().lower()
        if lowered in _TRUE_VALUES:
            return True
        if lowered in _FALSE_VALUES:
            return False
    raise HTTPException(status_code=400, detail=f"{field} must be true or false")


async def get_bot_member(request: Request, guild_id: int) -> dict[str, Any]:
    bot_user = getattr(request.app.state.runtime, "bot_user", None) or {}
    bot_id = bot_user.get("id")
    if not bot_id:
        raise HTTPException(status_code=503, detail="Bot identity is not available yet")
    return await request.app.state.discord.get_member(guild_id, int(bot_id))


async def require_bot_member(request: Request, guild_id: int) -> dict[str, Any]:
    try:
        return await get_bot_member(request, guild_id)
    except HTTPException as exc:
        # Preserve transient/rate-limit/server errors; only translate a
        # missing bot membership (or missing identity) into an availability error.
        if exc.status_code == 429 or exc.status_code >= 500:
            raise
        raise HTTPException(status_code=503, detail="Bot is not available in this server") from exc


def role_color_hex(value: Any) -> str:
    try:
        return f"#{int(value or 0):06x}"
    except Exception:
        return "#000000"


async def get_role_or_404(request: Request, guild_id: int, role_id: int) -> dict[str, Any]:
    roles = await request.app.state.discord.get_guild_roles(guild_id)
    for role in roles:
        if str(role.get("id")) == str(role_id):
            return role
    raise HTTPException(status_code=404, detail="Role not found in this server")


async def assert_role_manageable(request: Request, guild_id: int, role_id: int) -> dict[str, Any]:
    """Ensure the bot can edit/assign a role based on Discord hierarchy."""
    role = await get_role_or_404(request, guild_id, role_id)
    if str(role.get("id")) == str(guild_id):
        raise HTTPException(status_code=400, detail="Cannot modify the @everyone role")
    if role.get("managed"):
        raise HTTPException(status_code=400, detail="That role is managed by an integration")

    roles = await request.app.state.discord.get_guild_roles(guild_id)
    bot_member = await require_bot_member(request, guild_id)
    bot_role_ids = {str(r) for r in (bot_member.get("roles") or [])}
    bot_top = max(
        (int(r.get("position") or 0) for r in roles if str(r.get("id")) in bot_role_ids),
        default=0,
    )
    if int(role.get("position") or 0) >= bot_top:
        raise HTTPException(status_code=403, detail="I cannot manage that role due to role hierarchy")
    return role


async def assert_member_role_editable(request: Request, guild_id: int, user_id: int) -> dict[str, Any]:
    """Ensure the bot is above the target member in the role hierarchy."""
    bot_user = getattr(request.app.state.runtime, "bot_user", None) or {}
    bot_id = int(bot_user.get("id") or 0)
    if bot_id and user_id == bot_id:
        raise HTTPException(status_code=403, detail="Cannot change the bot's own roles")
    try:
        target = await request.app.state.discord.get_member(guild_id, user_id)
    except HTTPException as exc:
        if exc.status_code == 404:
            raise HTTPException(status_code=404, detail="Member not found in this server") from exc
        raise
    if target.get("user", {}).get("bot") and int(target.get("user", {}).get("id") or 0) == bot_id:
        raise HTTPException(status_code=403, detail="Cannot change the bot's own roles")
    bot_member = await require_bot_member(request, guild_id)
    roles = await request.app.state.discord.get_guild_roles(guild_id)
    role_pos = {str(r.get("id")): int(r.get("position") or 0) for r in roles}
    bot_top = max((role_pos.get(str(rid), 0) for rid in (bot_member.get("roles") or [])), default=0)
    target_top = max((role_pos.get(str(rid), 0) for rid in (target.get("roles") or [])), default=0)
    if target_top >= bot_top:
        raise HTTPException(status_code=403, detail="I cannot manage this member's roles due to role hierarchy")
    return target


async def get_channel_from_guild(request: Request, guild_id: int, channel_id: int) -> dict[str, Any]:
    discord = request.app.state.discord
    channels = await discord.get_guild_channels(guild_id)
    for channel in channels:
        if str(channel.get("id")) == str(channel_id):
            return channel
    # Threads are not returned by GET /guilds/{id}/channels, so resolve them
    # directly and verify they still belong to this guild.
    try:
        channel = await discord.get_channel(channel_id)
    except HTTPException as exc:
        if exc.status_code == 404:
            raise HTTPException(status_code=404, detail="Channel not found in this server") from exc
        raise
    if not isinstance(channel, dict) or str(channel.get("guild_id") or "") != str(guild_id):
        raise HTTPException(status_code=404, detail="Channel not found in this server")
    return channel


async def validate_setting_ids(
    request: Request,
    guild_id: int,
    values: dict[str, Any],
    channel_fields: set[str],
    role_fields: set[str],
) -> None:
    """Validate channel/role IDs in a settings patch belong to the guild."""
    need_channels = any(k in channel_fields and values.get(k) not in (None, "", 0, "0") for k in values)
    need_roles = any(k in role_fields and values.get(k) not in (None, "", 0, "0") for k in values)
    if not need_channels and not need_roles:
        return

    channels = await request.app.state.discord.get_guild_channels(guild_id) if need_channels else []
    roles = await request.app.state.discord.get_guild_roles(guild_id) if need_roles else []
    channel_map = {str(c.get("id")): c for c in channels}
    role_ids = {str(r.get("id")) for r in roles}

    for key, value in values.items():
        if key in channel_fields and value not in (None, "", 0, "0"):
            channel = channel_map.get(str(value))
            if not channel:
                raise HTTPException(status_code=400, detail=f"Channel for {key} was not found in this server")
            ctype = channel.get("type")
            if key == "ticket_category_id":
                if ctype != CATEGORY_TYPE:
                    raise HTTPException(status_code=400, detail="ticket_category_id must be a category channel")
            elif ctype not in TEXT_CHANNEL_TYPES:
                raise HTTPException(status_code=400, detail=f"{key} must be a text/announcement channel")
        if key in role_fields and value not in (None, "", 0, "0"):
            if str(value) not in role_ids:
                raise HTTPException(status_code=400, detail=f"Role for {key} was not found in this server")
