from __future__ import annotations

import logging
import re
import time
from datetime import UTC, datetime

import discord
from discord import app_commands
from discord.ext import commands

from config import ALLOWED_GUILD_ID
from utils.checks import guild_only, is_admin
from utils.embeds import error_embed, info_embed, success_embed

log = logging.getLogger("prime-bot")

MAX_TRIGGER_LENGTH = 100
MAX_RESPONSE_LENGTH = 1500
NO_MENTIONS = discord.AllowedMentions.none()


def normalize_trigger(value: str) -> str:
    """Normalize a trigger so matching is case-insensitive and space-tolerant."""
    return " ".join((value or "").split()).strip().lower()


def compile_trigger(trigger: str) -> re.Pattern[str] | None:
    normalized = normalize_trigger(trigger)
    if not normalized:
        return None
    parts = normalized.split()
    core = r"\s+".join(re.escape(part) for part in parts)
    left = r"(?<!\w)" if (normalized[0].isalnum() or normalized[0] == "_") else ""
    right = r"(?!\w)" if (normalized[-1].isalnum() or normalized[-1] == "_") else ""
    try:
        return re.compile(left + core + right, re.IGNORECASE)
    except re.error:
        return None


def _display_trigger(trigger: str) -> str:
    safe = trigger.replace("`", "'")
    if len(safe) > 96:
        safe = safe[:95] + "…"
    return f"`{safe}`"


def trigger_matches(content: str, trigger: str) -> bool:
    """Return True when the trigger appears as a whole word or phrase."""
    normalized = normalize_trigger(trigger)
    text = (content or "").strip()
    if not normalized or not text:
        return False
    pattern = compile_trigger(normalized)
    return pattern.search(text) is not None if pattern else False


def _utcnow_iso() -> str:
    return datetime.now(UTC).isoformat()


class Autoresponses(commands.Cog):
    """Saved chat replies triggered by words or phrases."""

    CACHE_TTL = 30.0

    def __init__(self, bot: commands.Bot):
        self.bot = bot
        # guild_id -> (cached_at_monotonic, [(pattern, response), ...])
        self._cache: dict[int, tuple[float, list[tuple[re.Pattern[str], str]]]] = {}

    def _invalidate(self, guild_id: int) -> None:
        self._cache.pop(guild_id, None)

    async def _get_responses(self, guild_id: int) -> list[tuple[re.Pattern[str], str]]:
        now = time.monotonic()
        cached = self._cache.get(guild_id)
        if cached and now - cached[0] < self.CACHE_TTL:
            return cached[1]
        rows = await self.bot.db.fetchall(
            "SELECT trigger, response FROM auto_responses WHERE guild_id = ? "
            "ORDER BY LENGTH(trigger) DESC, trigger ASC",
            (guild_id,),
        )
        compiled: list[tuple[re.Pattern[str], str]] = []
        for row in rows:
            response_text = str(row["response"] or "").strip()
            if not response_text:
                continue
            pattern = compile_trigger(str(row["trigger"] or ""))
            if pattern is None:
                continue
            compiled.append((pattern, response_text))
        self._cache[guild_id] = (now, compiled)
        return compiled

    autorespons = app_commands.Group(
        name="autorespons",
        description="Save automatic replies for specific words or phrases.",
    )

    @autorespons.command(name="add", description="Save or update an auto-response for a word or phrase.")
    @app_commands.describe(
        trigger="Word or phrase to watch for (case-insensitive)",
        response="Reply the bot sends when the trigger is typed",
    )
    @guild_only()
    @is_admin()
    @app_commands.checks.cooldown(3, 10.0, key=lambda i: (i.guild_id, i.user.id))
    async def add_response(self, interaction: discord.Interaction, trigger: str, response: str):
        gid = interaction.guild_id
        assert gid is not None
        normalized = normalize_trigger(trigger)
        if not normalized:
            await interaction.response.send_message(
                embed=error_embed("Invalid Trigger", "The trigger word or phrase cannot be empty."),
                ephemeral=True,
            )
            return
        if len(normalized) > MAX_TRIGGER_LENGTH:
            await interaction.response.send_message(
                embed=error_embed(
                    "Trigger Too Long",
                    f"The trigger must be {MAX_TRIGGER_LENGTH} characters or fewer.",
                ),
                ephemeral=True,
            )
            return
        response_text = (response or "").strip()
        if not response_text:
            await interaction.response.send_message(
                embed=error_embed("Invalid Response", "The saved response cannot be empty."),
                ephemeral=True,
            )
            return
        if len(response_text) > MAX_RESPONSE_LENGTH:
            await interaction.response.send_message(
                embed=error_embed(
                    "Response Too Long",
                    f"The saved response must be {MAX_RESPONSE_LENGTH} characters or fewer.",
                ),
                ephemeral=True,
            )
            return

        existing = await self.bot.db.fetchone(
            "SELECT 1 FROM auto_responses WHERE guild_id = ? AND trigger = ?",
            (gid, normalized),
        )
        now = _utcnow_iso()
        await self.bot.db.execute(
            "INSERT INTO auto_responses (guild_id, trigger, response, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?) "
            "ON CONFLICT(guild_id, trigger) DO UPDATE SET "
            "response = excluded.response, updated_at = excluded.updated_at",
            (gid, normalized, response_text, now, now),
        )
        self._invalidate(gid)
        action = "updated" if existing else "saved"
        await interaction.response.send_message(
            embed=success_embed(
                "Auto-Response Saved",
                f"Auto-response {action} for {_display_trigger(normalized)}.\n"
                f"When someone types **{normalized.replace('*', '')}**, I will reply with the saved message.",
            ),
            ephemeral=True,
        )

    @autorespons.command(name="remove", description="Remove a saved auto-response.")
    @app_commands.describe(trigger="Word or phrase whose auto-response should be removed")
    @guild_only()
    @is_admin()
    @app_commands.checks.cooldown(3, 10.0, key=lambda i: (i.guild_id, i.user.id))
    async def remove_response(self, interaction: discord.Interaction, trigger: str):
        gid = interaction.guild_id
        assert gid is not None
        normalized = normalize_trigger(trigger)
        if not normalized:
            await interaction.response.send_message(
                embed=error_embed("Invalid Trigger", "The trigger word or phrase cannot be empty."),
                ephemeral=True,
            )
            return
        existing = await self.bot.db.fetchone(
            "SELECT 1 FROM auto_responses WHERE guild_id = ? AND trigger = ?",
            (gid, normalized),
        )
        if not existing:
            await interaction.response.send_message(
                embed=error_embed(
                    "Auto-Response Not Found",
                    f"No auto-response is saved for {_display_trigger(normalized)}.",
                ),
                ephemeral=True,
            )
            return
        await self.bot.db.execute(
            "DELETE FROM auto_responses WHERE guild_id = ? AND trigger = ?",
            (gid, normalized),
        )
        self._invalidate(gid)
        await interaction.response.send_message(
            embed=success_embed(
                "Auto-Response Removed",
                f"Auto-response for {_display_trigger(normalized)} was removed.",
            ),
            ephemeral=True,
        )

    @autorespons.command(name="list", description="List saved auto-responses for this server.")
    @guild_only()
    @is_admin()
    @app_commands.checks.cooldown(3, 10.0, key=lambda i: (i.guild_id, i.user.id))
    async def list_responses(self, interaction: discord.Interaction):
        gid = interaction.guild_id
        assert gid is not None
        rows = await self.bot.db.fetchall(
            "SELECT trigger, response FROM auto_responses WHERE guild_id = ? ORDER BY trigger ASC",
            (gid,),
        )
        if not rows:
            await interaction.response.send_message(
                embed=info_embed(
                    "Auto Responses",
                    "No auto-responses are saved yet.\nUse `/autorespons add` to create one.",
                ),
                ephemeral=True,
            )
            return
        embed = info_embed(
            "Auto Responses",
            f"**{len(rows)}** auto-response(s) saved for this server.",
        )
        for row in rows[:15]:
            response_text = " ".join(str(row["response"] or "").split())
            if len(response_text) > 120:
                response_text = response_text[:119].rstrip() + "…"
            embed.add_field(
                name=_display_trigger(str(row["trigger"] or "")),
                value=response_text or "`Empty`",
                inline=False,
            )
        if len(rows) > 15:
            embed.add_field(
                name="More",
                value=f"Showing the first 15 of {len(rows)}. Remove unused responses to see the rest.",
                inline=False,
            )
        await interaction.response.send_message(embed=embed, ephemeral=True)

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message) -> None:
        if message.guild is None or message.author.bot or message.webhook_id is not None:
            return
        if ALLOWED_GUILD_ID and message.guild.id != ALLOWED_GUILD_ID:
            return
        content = (message.content or "").strip()
        if not content:
            return
        responses = await self._get_responses(message.guild.id)
        if not responses:
            return
        for pattern, response_text in responses:
            if not pattern.search(content):
                continue
            try:
                await message.channel.send(
                    response_text[:2000],
                    allowed_mentions=NO_MENTIONS,
                )
            except Exception:
                log.warning(
                    "Failed to send auto-response in guild %s channel %s",
                    message.guild.id,
                    getattr(message.channel, "id", "?"),
                    exc_info=True,
                )
            return


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(Autoresponses(bot))
