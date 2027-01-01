from __future__ import annotations

import logging
from datetime import UTC, datetime

import discord
from discord import app_commands
from discord.ext import commands

from utils.checks import guild_only, is_admin
from utils.embeds import (
    base_embed,
    error_embed,
    success_embed,
    warning_embed,
)

log = logging.getLogger("prime-bot")

SUGGEST_UP = "pg:suggest:up"
SUGGEST_DOWN = "pg:suggest:down"


class SuggestionModal(discord.ui.Modal, title="Submit a Suggestion"):
    suggestion = discord.ui.TextInput(label="Your suggestion", style=discord.TextStyle.paragraph, min_length=5, max_length=1000, placeholder="Describe your suggestion clearly...")

    def __init__(self, cog: Suggestions):
        super().__init__()
        self.cog = cog

    async def on_submit(self, interaction: discord.Interaction):
        await self.cog.create_suggestion(interaction, str(self.suggestion))


class SuggestionView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(label="Upvote", style=discord.ButtonStyle.success, emoji="👍", custom_id=SUGGEST_UP)
    async def up(self, interaction: discord.Interaction, button: discord.ui.Button):
        cog = interaction.client.get_cog("Suggestions")
        if cog:
            await cog.handle_vote(interaction, 1)  # type: ignore

    @discord.ui.button(label="Downvote", style=discord.ButtonStyle.danger, emoji="👎", custom_id=SUGGEST_DOWN)
    async def down(self, interaction: discord.Interaction, button: discord.ui.Button):
        cog = interaction.client.get_cog("Suggestions")
        if cog:
            await cog.handle_vote(interaction, -1)  # type: ignore


class Suggestions(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    async def cog_load(self):
        self.bot.add_view(SuggestionView())

    suggestions = app_commands.Group(name="suggestions", description="Suggestion system configuration.")
    suggestion = app_commands.Group(name="suggestion", description="Manage suggestions.")

    @suggestions.command(name="setup", description="Set the suggestion channel.")
    @app_commands.describe(channel="Channel where suggestions will be posted")
    @guild_only()
    @is_admin()
    @app_commands.checks.cooldown(2, 10.0, key=lambda i: (i.guild_id, i.user.id))
    async def setup(self, interaction: discord.Interaction, channel: discord.TextChannel):
        await self.bot.db.set_guild_setting(interaction.guild_id, "suggest_channel_id", channel.id)
        await interaction.response.send_message(embed=success_embed("Suggestions Configured", f"Suggestions will be posted in {channel.mention}."), ephemeral=True)

    @app_commands.command(name="suggest", description="Submit a suggestion.")
    @guild_only()
    @app_commands.checks.cooldown(3, 10.0, key=lambda i: (i.guild_id, i.user.id))
    async def suggest(self, interaction: discord.Interaction):
        s = await self.bot.db.get_guild_settings(interaction.guild_id)  # type: ignore
        if not s.get("suggest_channel_id"):
            return await interaction.response.send_message(embed=error_embed("Not Configured", "The suggestion channel is not configured yet. Ask an admin to run `/suggestions setup`."), ephemeral=True)
        await interaction.response.send_modal(SuggestionModal(self))

    async def create_suggestion(self, interaction: discord.Interaction, content: str):
        if not interaction.guild or not isinstance(interaction.user, discord.Member):
            return await interaction.response.send_message(embed=error_embed("Server Only", "Use this in a server."), ephemeral=True)
        s = await self.bot.db.get_guild_settings(interaction.guild.id)
        channel_id = s.get("suggest_channel_id")
        channel = interaction.guild.get_channel(int(channel_id)) if channel_id else None
        if not isinstance(channel, discord.TextChannel):
            return await interaction.response.send_message(embed=error_embed("Not Configured", "Suggestion channel is missing or invalid."), ephemeral=True)

        embed = base_embed("💡 New Suggestion", content)
        embed.add_field(name="Author", value=interaction.user.mention, inline=True)
        embed.add_field(name="Status", value="🟡 Pending", inline=True)
        embed.add_field(name="Votes", value="👍 0 | 👎 0", inline=True)
        embed.set_footer(text="ᴘʀɪᴍᴇ ɢᴇɴᴇʀᴀᴛɪᴏɴ ᴀssɪsᴛᴀɴᴛ • Suggestion")
        try:
            msg = await channel.send(embed=embed, view=SuggestionView())
        except discord.HTTPException as exc:
            return await interaction.response.send_message(embed=error_embed("Could Not Post Suggestion", f"I couldn't post in {channel.mention}. ({exc})"), ephemeral=True)
        try:
            await self.bot.db.execute(
                "INSERT INTO suggestions (guild_id, channel_id, message_id, author_id, content, status, created_at) VALUES (?, ?, ?, ?, ?, 'pending', ?)",
                (interaction.guild.id, channel.id, msg.id, interaction.user.id, content, datetime.now(UTC).isoformat())
            )
        except Exception:
            log.exception("Failed to save suggestion for message %s", msg.id)
            try:
                await msg.delete()
            except Exception:
                pass
            return await interaction.response.send_message(embed=error_embed("Suggestion Failed", "I couldn't save your suggestion. Please try again."), ephemeral=True)
        await interaction.response.send_message(embed=success_embed("Suggestion Submitted", f"Your suggestion was posted in {channel.mention}."), ephemeral=True)

    async def _refresh_counts(self, suggestion_id: int, message: discord.Message, status: str | None = None, reason: str | None = None, reviewer: discord.Member | None = None):
        row = await self.bot.db.fetchone("SELECT * FROM suggestions WHERE id = ?", (suggestion_id,))
        if not row:
            return
        up = await self.bot.db.fetchone("SELECT COUNT(*) as c FROM suggestion_votes WHERE suggestion_id = ? AND vote = 1", (suggestion_id,))
        down = await self.bot.db.fetchone("SELECT COUNT(*) as c FROM suggestion_votes WHERE suggestion_id = ? AND vote = -1", (suggestion_id,))
        upc = int(up["c"]) if up else 0
        downc = int(down["c"]) if down else 0
        status = status or row["status"]
        if reason is None:
            reason = row["reason"]
        reviewer_id = reviewer.id if reviewer is not None else row["reviewed_by"]
        status_map = {"pending": "🟡 Pending", "approved": "✅ Approved", "denied": "❌ Denied", "considered": "🔎 Considered"}
        embed = base_embed("💡 Suggestion", row["content"])
        embed.add_field(name="Author", value=f"<@{row['author_id']}>", inline=True)
        embed.add_field(name="Status", value=status_map.get(status, status), inline=True)
        embed.add_field(name="Votes", value=f"👍 {upc} | 👎 {downc}", inline=True)
        if reason:
            embed.add_field(name="Staff Note", value=str(reason)[:1000], inline=False)
        if reviewer_id:
            embed.add_field(name="Reviewed By", value=f"<@{int(reviewer_id)}>", inline=True)
        try:
            await message.edit(embed=embed, view=SuggestionView())
        except Exception:
            pass

    async def handle_vote(self, interaction: discord.Interaction, vote: int):
        if not interaction.guild or not interaction.message:
            return await interaction.response.send_message(embed=error_embed("Server Only", "Use this in a server."), ephemeral=True)
        row = await self.bot.db.fetchone("SELECT * FROM suggestions WHERE message_id = ?", (interaction.message.id,))
        if not row:
            return await interaction.response.send_message(embed=error_embed("Not Found", "This suggestion is not in the database."), ephemeral=True)
        if row["status"] != "pending":
            return await interaction.response.send_message(embed=warning_embed("Voting Closed", "Voting is closed because this suggestion has already been reviewed."), ephemeral=True)
        await self.bot.db.execute(
            "INSERT INTO suggestion_votes (suggestion_id, user_id, vote) VALUES (?, ?, ?) "
            "ON CONFLICT(suggestion_id, user_id) DO UPDATE SET vote=excluded.vote",
            (row["id"], interaction.user.id, vote)
        )
        await self._refresh_counts(int(row["id"]), interaction.message)
        await interaction.response.send_message(embed=success_embed("Vote Recorded", "Your vote has been recorded."), ephemeral=True)

    async def _review(self, interaction: discord.Interaction, message_id: str, status: str, reason: str | None):
        if not interaction.guild or not isinstance(interaction.user, discord.Member):
            return await interaction.response.send_message(embed=error_embed("Server Only", "Use this in a server."), ephemeral=True)
        try:
            mid = int(message_id)
        except ValueError:
            return await interaction.response.send_message(embed=error_embed("Invalid ID", "Provide a valid message ID."), ephemeral=True)
        row = await self.bot.db.fetchone("SELECT * FROM suggestions WHERE guild_id = ? AND message_id = ?", (interaction.guild.id, mid))
        if not row:
            return await interaction.response.send_message(embed=error_embed("Not Found", "Suggestion not found."), ephemeral=True)
        await self.bot.db.execute(
            "UPDATE suggestions SET status = ?, reason = ?, reviewed_by = ?, reviewed_at = ? WHERE id = ?",
            (status, reason, interaction.user.id, datetime.now(UTC).isoformat(), row["id"])
        )
        channel = interaction.guild.get_channel(int(row["channel_id"]))
        if isinstance(channel, discord.TextChannel):
            try:
                msg = await channel.fetch_message(mid)
                await self._refresh_counts(int(row["id"]), msg, status=status, reason=reason, reviewer=interaction.user)
            except Exception:
                pass
        # notify author
        author = interaction.guild.get_member(int(row["author_id"]))
        if author:
            try:
                await author.send(f"Your suggestion in **{interaction.guild.name}** was **{status}**. {('Reason: ' + reason) if reason else ''}")
            except Exception:
                pass
        await interaction.response.send_message(embed=success_embed("Suggestion Updated", f"Suggestion marked as **{status}**."), ephemeral=True)

    @suggestion.command(name="approve", description="Approve a suggestion.")
    @app_commands.describe(message_id="Suggestion message ID", reason="Optional note")
    @guild_only()
    @is_admin()
    @app_commands.checks.cooldown(3, 10.0, key=lambda i: (i.guild_id, i.user.id))
    async def approve(self, interaction: discord.Interaction, message_id: str, reason: str | None = None):
        await self._review(interaction, message_id, "approved", reason)

    @suggestion.command(name="deny", description="Deny a suggestion.")
    @app_commands.describe(message_id="Suggestion message ID", reason="Optional note")
    @guild_only()
    @is_admin()
    @app_commands.checks.cooldown(3, 10.0, key=lambda i: (i.guild_id, i.user.id))
    async def deny(self, interaction: discord.Interaction, message_id: str, reason: str | None = None):
        await self._review(interaction, message_id, "denied", reason)

    @suggestion.command(name="consider", description="Mark a suggestion as considered.")
    @app_commands.describe(message_id="Suggestion message ID", reason="Optional note")
    @guild_only()
    @is_admin()
    @app_commands.checks.cooldown(3, 10.0, key=lambda i: (i.guild_id, i.user.id))
    async def consider(self, interaction: discord.Interaction, message_id: str, reason: str | None = None):
        await self._review(interaction, message_id, "considered", reason)


async def setup(bot: commands.Bot):
    await bot.add_cog(Suggestions(bot))
