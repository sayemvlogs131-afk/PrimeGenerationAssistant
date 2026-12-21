from __future__ import annotations

import asyncio
import json
import logging
import os
from typing import Any

import discord
from discord import app_commands
from discord.ext import commands

from config import ALLOWED_GUILD_ID, settings
from utils.checks import guild_only
from utils.embeds import error_embed, success_embed, warning_embed

log = logging.getLogger("prime-bot")

STATE_PATH = os.path.join("data", "voice_state.json")
VOICE_TYPES = (discord.VoiceChannel, discord.StageChannel)


async def voice_access(interaction: discord.Interaction) -> bool:
    """Only the owner/administrators may control where the bot sits."""
    if settings.owner_id and interaction.user.id == settings.owner_id:
        return True
    app = interaction.client.application
    if app and app.owner and interaction.user.id == app.owner.id:
        return True
    if isinstance(interaction.user, discord.Member) and interaction.user.guild_permissions.administrator:
        return True
    raise app_commands.CheckFailure("Only the bot owner or a server administrator can use voice commands.")


class Voice(commands.Cog):
    """Persistent voice presence: join once, stay until the PC shuts down."""

    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self._lock = asyncio.Lock()
        self._intended_leave: set[int] = set()
        self._reconnect_tasks: dict[int, asyncio.Task[Any]] = {}
        self._restored = False
        self.state: dict[str, dict[str, int]] = self._load_state()

    # ---------- persistent state ----------

    def _load_state(self) -> dict[str, dict[str, int]]:
        try:
            with open(STATE_PATH, "r", encoding="utf-8") as handle:
                data = json.load(handle)
            if isinstance(data, dict):
                return {
                    str(key): value
                    for key, value in data.items()
                    if isinstance(value, dict) and "channel_id" in value
                }
        except (OSError, ValueError, TypeError):
            pass
        return {}

    def _save_state(self) -> None:
        os.makedirs(os.path.dirname(STATE_PATH) or ".", exist_ok=True)
        temp = STATE_PATH + ".tmp"
        with open(temp, "w", encoding="utf-8") as handle:
            json.dump(self.state, handle, indent=2)
        os.replace(temp, STATE_PATH)

    # ---------- connection helpers ----------

    async def _connect(
        self,
        guild: discord.Guild,
        channel_id: int,
        requester_id: int | None = None,
        *,
        timeout: float = 30.0,
    ) -> discord.VoiceProtocol:
        if ALLOWED_GUILD_ID and guild.id != ALLOWED_GUILD_ID:
            raise app_commands.CheckFailure("Voice commands are limited to ᴘʀɪᴍᴇ ɢᴇɴᴇʀᴀᴛɪᴏɴ.")

        channel = guild.get_channel(channel_id)
        if not isinstance(channel, VOICE_TYPES):
            raise RuntimeError("That voice channel no longer exists.")

        existing = guild.voice_client
        if existing and existing.channel and existing.channel.id == channel_id and existing.is_connected():
            self._remember(guild.id, channel_id, requester_id)
            return existing

        async with self._lock:
            if existing and existing.channel:
                self._intended_leave.add(guild.id)
                try:
                    await existing.disconnect(force=True)
                finally:
                    self._intended_leave.discard(guild.id)
            voice = await channel.connect(reconnect=True, timeout=timeout)
            self._remember(guild.id, channel_id, requester_id)
            return voice

    def _remember(self, guild_id: int, channel_id: int, requester_id: int | None) -> None:
        previous = self.state.get(str(guild_id), {})
        self.state[str(guild_id)] = {
            "channel_id": channel_id,
            "user_id": requester_id or int(previous.get("user_id", 0)),
        }
        self._save_state()

    def _forget(self, guild_id: int) -> None:
        task = self._reconnect_tasks.pop(guild_id, None)
        if task and not task.done():
            task.cancel()
        if self.state.pop(str(guild_id), None) is not None:
            self._save_state()

    # ---------- startup restore ----------

    async def _restore_saved(self) -> None:
        # Wait for gateway voice states to settle after login.
        await asyncio.sleep(4)
        for key, info in list(self.state.items()):
            try:
                guild_id = int(key)
            except (TypeError, ValueError):
                self.state.pop(key, None)
                continue
            guild = self.bot.get_guild(guild_id)
            if not guild:
                continue
            try:
                channel_id = int(info["channel_id"])
            except (KeyError, TypeError, ValueError):
                self.state.pop(key, None)
                continue
            channel = guild.get_channel(channel_id)
            if not isinstance(channel, VOICE_TYPES):
                log.warning("Saved voice channel %s is gone; clearing saved state.", channel_id)
                self.state.pop(key, None)
                self._save_state()
                continue
            try:
                await self._connect(guild, channel_id, info.get("user_id"))
                log.info("Restored voice connection: %s → %s", guild.name, channel.name)
            except Exception:
                log.exception("Failed to restore saved voice connection in %s", guild.name)

    @commands.Cog.listener()
    async def on_ready(self) -> None:
        if self._restored:
            return
        self._restored = True
        asyncio.create_task(self._restore_saved())

    # ---------- auto rejoin if disconnected ----------

    @commands.Cog.listener()
    async def on_voice_state_update(
        self,
        member: discord.Member,
        before: discord.VoiceState,
        after: discord.VoiceState,
    ) -> None:
        if self.bot.user is None or member.id != self.bot.user.id:
            return
        guild_id = member.guild.id
        key = str(guild_id)
        if key not in self.state or before.channel is None:
            return

        if after.channel is not None:
            # The bot was moved into another channel; remember the new home.
            if after.channel.id != self.state[key].get("channel_id"):
                self._remember(guild_id, after.channel.id, self.state[key].get("user_id"))
            return

        if guild_id in self._intended_leave:
            return
        task = self._reconnect_tasks.get(guild_id)
        if task and not task.done():
            return
        self._reconnect_tasks[guild_id] = asyncio.create_task(self._rejoin(guild_id))

    async def _rejoin(self, guild_id: int) -> None:
        await asyncio.sleep(5)
        key = str(guild_id)
        try:
            for attempt in range(3):
                if guild_id in self._intended_leave or key not in self.state:
                    return
                guild = self.bot.get_guild(guild_id)
                if not guild:
                    return
                info = self.state[key]
                try:
                    channel_id = int(info["channel_id"])
                except (KeyError, TypeError, ValueError):
                    self._forget(guild_id)
                    return
                channel = guild.get_channel(channel_id)
                if not isinstance(channel, VOICE_TYPES):
                    log.warning("Voice channel %s was deleted; stopping auto-rejoin.", channel_id)
                    self._forget(guild_id)
                    return
                try:
                    await self._connect(guild, channel_id, info.get("user_id"))
                    log.info("Rejoined voice channel %s after disconnect.", channel.name)
                    return
                except Exception:
                    log.warning("Voice rejoin attempt %s/3 failed for %s", attempt + 1, channel.name)
                    await asyncio.sleep(10)
        finally:
            self._reconnect_tasks.pop(guild_id, None)

    # ---------- commands ----------

    @app_commands.command(name="join", description="Join your voice channel and stay until this PC shuts down.")
    @guild_only()
    @app_commands.check(voice_access)
    @app_commands.checks.cooldown(3, 10.0, key=lambda i: (i.guild_id, i.user.id))
    async def join(self, interaction: discord.Interaction) -> None:
        member = interaction.user
        if not isinstance(member, discord.Member) or member.voice is None or member.voice.channel is None:
            await interaction.response.send_message(
                embed=warning_embed(
                    "Join a Voice Channel First",
                    "Connect to a voice channel in this server, then run `/join` again.",
                ),
                ephemeral=True,
            )
            return

        channel = member.voice.channel
        await interaction.response.defer(ephemeral=True, thinking=True)
        try:
            await self._connect(interaction.guild, channel.id, member.id)  # type: ignore[arg-type]
        except Exception as exc:
            log.exception("Voice join failed")
            await interaction.followup.send(
                embed=error_embed("Could Not Join", f"I couldn't connect to **{channel.name}**: {exc}"),
                ephemeral=True,
            )
            return

        embed = success_embed(
            "Joined Voice Channel",
            f"Connected to **{channel.name}**.\n\n"
            "I will stay here until this PC shuts down, and I'll rejoin automatically after a restart.",
        )
        embed.add_field(name="🔒 Stays connected", value="No idle timeout — no one needs to re-invite me.", inline=False)
        await interaction.followup.send(embed=embed, ephemeral=True)

    @app_commands.command(name="leave", description="Manually disconnect the bot from voice.")
    @guild_only()
    @app_commands.check(voice_access)
    @app_commands.checks.cooldown(3, 10.0, key=lambda i: (i.guild_id, i.user.id))
    async def leave(self, interaction: discord.Interaction) -> None:
        guild = interaction.guild
        assert guild is not None
        voice = guild.voice_client
        if voice and voice.channel:
            name = voice.channel.name
            self._intended_leave.add(guild.id)
            try:
                await voice.disconnect(force=True)
            finally:
                self._intended_leave.discard(guild.id)
        else:
            name = "voice"
        self._forget(guild.id)
        await interaction.response.send_message(
            embed=success_embed("Left Voice", f"Disconnected from **{name}**. Automatic rejoin is disabled."),
            ephemeral=True,
        )

    @app_commands.command(name="voice-status", description="Show the saved voice channel and connection status.")
    @guild_only()
    @app_commands.check(voice_access)
    @app_commands.checks.cooldown(3, 10.0, key=lambda i: (i.guild_id, i.user.id))
    async def voice_status(self, interaction: discord.Interaction) -> None:
        guild = interaction.guild
        assert guild is not None
        info = self.state.get(str(guild.id))
        voice = guild.voice_client
        channel = voice.channel if voice and voice.channel else (
            guild.get_channel(int(info["channel_id"])) if info else None
        )
        connected = bool(voice and voice.is_connected())
        embed = success_embed("Voice Status", "Persistent voice presence is active." if connected else "Saved channel is set; reconnecting if needed.")
        embed.add_field(name="🔊 Channel", value=channel.mention if channel else "Not set", inline=True)
        embed.add_field(name="📶 Connected", value="Yes" if connected else "No", inline=True)
        embed.add_field(name="♻️ Auto-rejoin", value="Enabled", inline=True)
        await interaction.response.send_message(embed=embed, ephemeral=True)


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(Voice(bot))
