from __future__ import annotations

import asyncio
import json
import logging
import math
import os
import traceback
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import discord
from discord import app_commands
from discord.ext import commands

from config import ALLOWED_GUILD_ID, APP_ID, SERVER_NAME, settings
from database.database import Database
from utils.embeds import error_embed, warning_embed

LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO").upper()
logging.basicConfig(
    level=getattr(logging, LOG_LEVEL, logging.INFO),
    format="[%(asctime)s] [%(levelname)s] %(name)s: %(message)s",
)
log = logging.getLogger("prime-bot")

HEARTBEAT_PATH = Path(__file__).resolve().parent / "logs" / "bot_heartbeat.txt"
HEARTBEAT_INTERVAL = 15.0


COG_MODULES = [
    "cogs.configuration",
    "cogs.moderation",
    "cogs.automod",
    "cogs.autoresponses",
    "cogs.welcome",
    "cogs.tickets",
    "cogs.logging",
    "cogs.autoroles",
    "cogs.reaction_roles",
    "cogs.giveaways",
    "cogs.updates",
    "cogs.levels",
    "cogs.suggestions",
    "cogs.utility",
    "cogs.voice",
    "cogs.server_management",
    "cogs.testing",
    "cogs.owner",
]


class PrimeBot(commands.Bot):
    def __init__(self) -> None:
        intents = discord.Intents.default()
        intents.guilds = True
        intents.members = True
        intents.moderation = True
        intents.messages = True
        intents.message_content = True
        intents.reactions = True
        intents.voice_states = True

        super().__init__(
            command_prefix=commands.when_mentioned_or("!"),
            intents=intents,
            application_id=APP_ID,
            help_command=None,
            allowed_mentions=discord.AllowedMentions(everyone=False, roles=False, users=True, replied_user=False),
            activity=discord.Activity(type=discord.ActivityType.watching, name=settings.activity_text.replace("Watching ", "") or SERVER_NAME),
        )
        # Allow installing this app to both servers and user accounts ("Add to My Apps").
        # Guild-only command checks still apply where commands need a server.
        self.tree.allowed_installs = app_commands.AppInstallationType(guild=True, user=True)
        self.tree.allowed_contexts = app_commands.AppCommandContext(
            guild=True,
            dm_channel=True,
            private_channel=True,
        )
        self.db = Database(
            settings.database_path,
            remote_url=settings.turso_url,
            auth_token=settings.turso_auth_token,
        )
        self.start_time = datetime.now(UTC)
        self.settings = settings
        self._synced = False
        self._heartbeat_task: asyncio.Task[Any] | None = None

    def _write_heartbeat(self) -> None:
        ws = getattr(self, "ws", None)
        latency: float | None = None
        if self.is_ready():
            try:
                raw_latency = float(self.latency)
                if math.isfinite(raw_latency):
                    latency = round(raw_latency, 3)
            except Exception:
                latency = None
        payload = {
            "time": datetime.now(UTC).isoformat(),
            "pid": os.getpid(),
            "ready": self.is_ready(),
            "closed": self.is_closed(),
            "gateway_open": bool(getattr(ws, "open", False)),
            "latency": latency,
        }
        HEARTBEAT_PATH.parent.mkdir(parents=True, exist_ok=True)
        temp = HEARTBEAT_PATH.with_name(HEARTBEAT_PATH.name + ".tmp")
        temp.write_text(json.dumps(payload), encoding="utf-8")
        temp.replace(HEARTBEAT_PATH)

    async def _heartbeat_loop(self) -> None:
        try:
            while True:
                try:
                    self._write_heartbeat()
                except Exception:
                    log.debug("Heartbeat write failed", exc_info=True)
                await asyncio.sleep(HEARTBEAT_INTERVAL)
        except asyncio.CancelledError:
            return

    async def setup_hook(self) -> None:
        await self.db.init()
        if self.db.use_remote:
            log.info("Database connected to cloud: %s", settings.turso_url)
        else:
            log.info("Database initialized at %s", settings.database_path)
        self._heartbeat_task = asyncio.create_task(self._heartbeat_loop(), name="bot-heartbeat")

        for ext in COG_MODULES:
            try:
                await self.load_extension(ext)
                log.info("Loaded extension: %s", ext)
            except Exception:
                log.exception("Failed to load extension %s", ext)

        # Command sync strategy:
        # - Sync GLOBALLY so commands work in servers and "Add to My Apps" (user install).
        # - Clear guild-specific copies to prevent duplicate command entries.
        # Global commands can take a short while to appear after first sync.
        try:
            global_synced = await self.tree.sync()
            log.info("Synced %d global commands", len(global_synced))

            if settings.test_guild_id:
                guild_obj = discord.Object(id=settings.test_guild_id)
                self.tree.clear_commands(guild=guild_obj)
                await self.tree.sync(guild=guild_obj)
                log.info("Cleared guild command copies for %s (prevents duplicates)", settings.test_guild_id)
            self._synced = True
        except Exception:
            log.exception("Command sync failed (bot will continue running)")

    async def on_ready(self) -> None:
        log.info("Logged in as %s (%s)", self.user, self.user.id if self.user else "?")
        log.info("Connected to %d guild(s)", len(self.guilds))
        for g in self.guilds:
            if ALLOWED_GUILD_ID and g.id != ALLOWED_GUILD_ID:
                log.warning("Guild %s (%s) is not the allowed server. Leaving for safety.", g.name, g.id)
                try:
                    await g.leave()
                except Exception:
                    log.exception("Failed to leave unauthorized guild %s", g.id)

    async def on_guild_join(self, guild: discord.Guild) -> None:
        if ALLOWED_GUILD_ID and guild.id != ALLOWED_GUILD_ID:
            log.warning("Joined unauthorized guild %s (%s). Leaving.", guild.name, guild.id)
            await guild.leave()
            return
        await self.db.ensure_guild(guild.id)
        log.info("Joined allowed guild %s (%s)", guild.name, guild.id)

    async def close(self) -> None:
        log.info("Shutting down bot...")
        if self._heartbeat_task is not None:
            self._heartbeat_task.cancel()
            self._heartbeat_task = None
        try:
            await self.db.close()
        finally:
            await super().close()

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        # Allow DMs / user-install contexts; guild-specific commands enforce
        # `guild_only()` themselves. This also enables "Add to My Apps".
        if interaction.guild is None:
            return True
        if ALLOWED_GUILD_ID and interaction.guild_id != ALLOWED_GUILD_ID:
            await interaction.response.send_message(
                embed=error_embed("Unauthorized Server", "This bot is configured to operate only in ᴘʀɪᴍᴇ ɢᴇɴᴇʀᴀᴛɪᴏɴ."),
                ephemeral=True,
            )
            return False
        return True


bot = PrimeBot()


@bot.tree.error
async def on_app_command_error(interaction: discord.Interaction, error: app_commands.AppCommandError) -> None:
    # Unwrap CommandInvokeError
    original = error
    if isinstance(error, app_commands.CommandInvokeError):
        original = error.original

    if isinstance(error, app_commands.CommandOnCooldown):
        embed = warning_embed("Cooldown", f"Please wait **{error.retry_after:.1f}s** before using this command again.")
    elif isinstance(error, app_commands.BotMissingPermissions):
        perms = ", ".join(error.missing_permissions)
        embed = error_embed("Bot Missing Permissions", f"I need: `{perms}`. Please adjust my role/permissions.")
    elif isinstance(error, app_commands.MissingPermissions):
        perms = ", ".join(error.missing_permissions)
        embed = error_embed("Missing Permissions", f"You need: `{perms}`")
    elif isinstance(error, app_commands.CheckFailure):
        msg = str(error) or "You do not have permission to use this command."
        embed = error_embed("Permission Denied", msg)
    elif isinstance(error, app_commands.TransformerError):
        embed = error_embed("Invalid Argument", str(error))
    elif isinstance(original, discord.Forbidden):
        embed = error_embed("Action Blocked", "I don't have permission to do that. Check my role position and permissions.")
    elif isinstance(original, discord.NotFound):
        embed = error_embed("Not Found", "The requested resource was not found. It may have been deleted.")
    elif isinstance(original, discord.HTTPException):
        embed = error_embed("Discord API Error", f"Discord returned an error: {original.status} {original.text[:200]}")
    else:
        embed = error_embed("Something Went Wrong", "An unexpected error occurred. The issue was logged for the bot owner.")
        log.error("Unhandled command error: %s", error)
        traceback.print_exception(type(original), original, original.__traceback__)

    try:
        if interaction.response.is_done():
            await interaction.followup.send(embed=embed, ephemeral=True)
        else:
            await interaction.response.send_message(embed=embed, ephemeral=True)
    except Exception:
        log.exception("Failed to send error response")


async def main() -> None:
    token = settings.token
    if not token or token == "YOUR_DISCORD_BOT_TOKEN_HERE":
        raise SystemExit(
            "DISCORD_TOKEN is missing. Create a .env file (see .env.example) and set your bot token."
        )
    async with bot:
        await bot.start(token)


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
