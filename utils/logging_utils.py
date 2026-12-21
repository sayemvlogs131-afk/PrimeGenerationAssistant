from __future__ import annotations

import discord


async def get_log_channel(bot, guild: discord.Guild, kind: str = "default") -> discord.abc.Messageable | None:
    settings = await bot.db.get_guild_settings(guild.id)
    key_map = {
        "mod": "modlog_channel_id",
        "message": "message_log_channel_id",
        "member": "member_log_channel_id",
        "server": "server_log_channel_id",
        "ticket": "ticket_log_channel_id",
        "default": "log_channel_id",
    }
    channel_id = settings.get(key_map.get(kind, "log_channel_id")) or settings.get("log_channel_id")
    if not channel_id:
        return None
    channel = guild.get_channel(int(channel_id))
    if channel is None:
        try:
            channel = await guild.fetch_channel(int(channel_id))
        except Exception:
            return None
    return channel  # type: ignore


async def send_log(bot, guild: discord.Guild, kind: str, embed: discord.Embed) -> None:
    channel = await get_log_channel(bot, guild, kind)
    if channel is None:
        return
    try:
        await channel.send(embed=embed)
    except Exception:
        # Logging should never break main flows
        pass
