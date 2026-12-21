from __future__ import annotations

import asyncio
import random
from datetime import UTC, datetime

import discord
from discord import app_commands
from discord.ext import commands

from utils.checks import guild_only, is_admin
from utils.embeds import (
    base_embed,
    error_embed,
    info_embed,
    success_embed,
    warning_embed,
)
from utils.helpers import parse_duration
from utils.logging_utils import send_log

GIVEAWAY_CUSTOM_ID = "pg:giveaway:enter"


def parse_end_time(duration: str) -> datetime | None:
    td = parse_duration(duration)
    if not td:
        return None
    if td.total_seconds() < 10 or td.total_seconds() > 60 * 60 * 24 * 30:
        return None
    return datetime.now(UTC) + td


class GiveawayView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(label="Enter Giveaway", style=discord.ButtonStyle.success, emoji="🎉", custom_id=GIVEAWAY_CUSTOM_ID)
    async def enter(self, interaction: discord.Interaction, button: discord.ui.Button):
        cog = interaction.client.get_cog("Giveaways")
        if cog:
            await cog.handle_enter(interaction)  # type: ignore


class Giveaways(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self._tasks: dict[int, asyncio.Task] = {}
        self._loaded = False

    async def cog_load(self):
        self.bot.add_view(GiveawayView())

    async def cog_unload(self):
        for t in self._tasks.values():
            t.cancel()

    giveaway = app_commands.Group(name="giveaway", description="Giveaway commands.")

    async def _schedule_giveaway(self, giveaway_id: int, ends_at: datetime):
        async def runner():
            try:
                now = datetime.now(UTC)
                delay = (ends_at - now).total_seconds()
                if delay > 0:
                    await asyncio.sleep(delay)
                await self.end_giveaway_by_id(giveaway_id)
            except asyncio.CancelledError:
                return
            except Exception:
                pass
        if giveaway_id in self._tasks:
            self._tasks[giveaway_id].cancel()
        self._tasks[giveaway_id] = asyncio.create_task(runner())

    async def _restore_active_giveaways(self):
        if self._loaded:
            return
        self._loaded = True
        rows = await self.bot.db.fetchall("SELECT id, ends_at FROM giveaways WHERE ended = 0")
        for r in rows:
            try:
                ends_at = datetime.fromisoformat(r["ends_at"])
                if ends_at.tzinfo is None:
                    ends_at = ends_at.replace(tzinfo=UTC)
            except Exception:
                continue
            await self._schedule_giveaway(int(r["id"]), ends_at)

    @commands.Cog.listener()
    async def on_ready(self):
        await self._restore_active_giveaways()

    async def handle_enter(self, interaction: discord.Interaction):
        if not interaction.guild or not interaction.message:
            return await interaction.response.send_message(embed=error_embed("Server Only", "Giveaways can only be used in a server."), ephemeral=True)
        row = await self.bot.db.fetchone("SELECT * FROM giveaways WHERE message_id = ?", (interaction.message.id,))
        if not row:
            return await interaction.response.send_message(embed=error_embed("Giveaway Not Found", "This giveaway is not in the database."), ephemeral=True)
        if int(row["ended"]) == 1:
            return await interaction.response.send_message(embed=warning_embed("Giveaway Ended", "This giveaway has already ended."), ephemeral=True)
        existing = await self.bot.db.fetchone("SELECT 1 FROM giveaway_entries WHERE giveaway_id = ? AND user_id = ?", (row["id"], interaction.user.id))
        if existing:
            return await interaction.response.send_message(embed=warning_embed("Already Entered", "You have already entered this giveaway."), ephemeral=True)
        await self.bot.db.execute("INSERT OR IGNORE INTO giveaway_entries (giveaway_id, user_id) VALUES (?, ?)", (row["id"], interaction.user.id))
        await interaction.response.send_message(embed=success_embed("Entry Confirmed", "You are now entered in this giveaway. Good luck!"), ephemeral=True)

    @giveaway.command(name="create", description="Create a giveaway.")
    @app_commands.describe(duration="Duration (e.g. 10m, 1h, 2d)", winners="Number of winners", prize="Prize", channel="Channel to post in")
    @guild_only()
    @is_admin()
    @app_commands.checks.cooldown(3, 10.0, key=lambda i: (i.guild_id, i.user.id))
    async def create(self, interaction: discord.Interaction, duration: str, winners: app_commands.Range[int, 1, 20], prize: str, channel: discord.TextChannel | None = None):
        assert interaction.guild
        ends_at = parse_end_time(duration)
        if not ends_at:
            return await interaction.response.send_message(embed=error_embed("Invalid Duration", "Use formats like `10m`, `1h`, `2d`. Min 10 seconds, max 30 days."), ephemeral=True)
        target = channel or interaction.channel
        if not isinstance(target, discord.TextChannel):
            return await interaction.response.send_message(embed=error_embed("Invalid Channel", "Please choose a text channel."), ephemeral=True)

        embed = base_embed("🎉 Giveaway", f"**Prize:** {prize}\n**Winners:** {winners}\n**Ends:** <t:{int(ends_at.timestamp())}:R> (<t:{int(ends_at.timestamp())}:F>)\n**Hosted by:** {interaction.user.mention}\n\nClick the button below to enter!", hero=False)
        embed.set_footer(text="ᴘʀɪᴍᴇ ɢᴇɴᴇʀᴀᴛɪᴏɴ ᴀssɪsᴛᴀɴᴛ • Giveaway")
        await interaction.response.defer(ephemeral=True)
        msg = await target.send(embed=embed, view=GiveawayView())
        cur = await self.bot.db.execute(
            "INSERT INTO giveaways (guild_id, channel_id, message_id, host_id, prize, winners_count, ends_at, ended, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, 0, ?)",
            (interaction.guild.id, target.id, msg.id, interaction.user.id, prize, winners, ends_at.isoformat(), datetime.now(UTC).isoformat())
        )
        gid = int(cur.lastrowid)
        await self._schedule_giveaway(gid, ends_at)
        await interaction.followup.send(embed=success_embed("Giveaway Created", f"Giveaway posted in {target.mention}."), ephemeral=True)
        await send_log(self.bot, interaction.guild, "server", base_embed("🎉 Giveaway Created", f"Prize: **{prize}**\nChannel: {target.mention}\nHost: {interaction.user.mention}"))

    async def _pick_winners(self, giveaway_id: int, count: int) -> list[int]:
        rows = await self.bot.db.fetchall("SELECT user_id FROM giveaway_entries WHERE giveaway_id = ?", (giveaway_id,))
        users = [int(r["user_id"]) for r in rows]
        if not users:
            return []
        if len(users) <= count:
            random.shuffle(users)
            return users
        return random.sample(users, count)

    async def end_giveaway_by_id(self, giveaway_id: int, reroll: bool = False):
        row = await self.bot.db.fetchone("SELECT * FROM giveaways WHERE id = ?", (giveaway_id,))
        if not row:
            return
        if int(row["ended"]) == 1 and not reroll:
            return
        guild = self.bot.get_guild(int(row["guild_id"]))
        if not guild:
            return
        channel = guild.get_channel(int(row["channel_id"]))
        if not isinstance(channel, discord.TextChannel):
            await self.bot.db.execute("UPDATE giveaways SET ended = 1 WHERE id = ?", (giveaway_id,))
            return
        try:
            msg = await channel.fetch_message(int(row["message_id"]))
        except Exception:
            msg = None

        winners = await self._pick_winners(giveaway_id, int(row["winners_count"]))
        await self.bot.db.execute("UPDATE giveaways SET ended = 1 WHERE id = ?", (giveaway_id,))
        if msg:
            ended_embed = base_embed("🎉 Giveaway Ended", f"**Prize:** {row['prize']}\n**Hosted by:** <@{row['host_id']}>", hero=False)
            if winners:
                ended_embed.add_field(name="Winner(s)", value=", ".join(f"<@{w}>" for w in winners), inline=False)
                await msg.edit(embed=ended_embed, view=None)
                await channel.send(f"Congratulations {', '.join(f'<@{w}>' for w in winners)}! You won **{row['prize']}**!")
            else:
                ended_embed.add_field(name="Winner(s)", value="No valid entries.", inline=False)
                await msg.edit(embed=ended_embed, view=None)
                await channel.send(embed=warning_embed("No Winners", f"No one entered the giveaway for **{row['prize']}**."))
        if giveaway_id in self._tasks:
            self._tasks.pop(giveaway_id, None)

    @giveaway.command(name="end", description="End a giveaway early by message ID.")
    @app_commands.describe(message_id="Giveaway message ID")
    @guild_only()
    @is_admin()
    @app_commands.checks.cooldown(3, 10.0, key=lambda i: (i.guild_id, i.user.id))
    async def end(self, interaction: discord.Interaction, message_id: str):
        try:
            mid = int(message_id)
        except ValueError:
            return await interaction.response.send_message(embed=error_embed("Invalid ID", "Provide a valid message ID."), ephemeral=True)
        row = await self.bot.db.fetchone("SELECT * FROM giveaways WHERE guild_id = ? AND message_id = ?", (interaction.guild_id, mid))
        if not row:
            return await interaction.response.send_message(embed=error_embed("Not Found", "No giveaway found with that message ID."), ephemeral=True)
        if int(row["ended"]) == 1:
            return await interaction.response.send_message(embed=warning_embed("Already Ended", "That giveaway has already ended."), ephemeral=True)
        await interaction.response.send_message(embed=success_embed("Ending Giveaway", "Ending the giveaway now..."), ephemeral=True)
        await self.end_giveaway_by_id(int(row["id"]))

    @giveaway.command(name="reroll", description="Reroll a winner for an ended giveaway.")
    @app_commands.describe(message_id="Giveaway message ID")
    @guild_only()
    @is_admin()
    @app_commands.checks.cooldown(3, 10.0, key=lambda i: (i.guild_id, i.user.id))
    async def reroll(self, interaction: discord.Interaction, message_id: str):
        try:
            mid = int(message_id)
        except ValueError:
            return await interaction.response.send_message(embed=error_embed("Invalid ID", "Provide a valid message ID."), ephemeral=True)
        row = await self.bot.db.fetchone("SELECT * FROM giveaways WHERE guild_id = ? AND message_id = ?", (interaction.guild_id, mid))
        if not row:
            return await interaction.response.send_message(embed=error_embed("Not Found", "No giveaway found with that message ID."), ephemeral=True)
        winners = await self._pick_winners(int(row["id"]), 1)
        if not winners:
            return await interaction.response.send_message(embed=warning_embed("No Entries", "There are no entries to reroll."), ephemeral=True)
        await interaction.response.send_message(embed=success_embed("Reroll Winner", f"New winner: <@{winners[0]}> for **{row['prize']}**!"))

    @giveaway.command(name="cancel", description="Cancel a giveaway and delete its record.")
    @app_commands.describe(message_id="Giveaway message ID")
    @guild_only()
    @is_admin()
    @app_commands.checks.cooldown(3, 10.0, key=lambda i: (i.guild_id, i.user.id))
    async def cancel(self, interaction: discord.Interaction, message_id: str):
        try:
            mid = int(message_id)
        except ValueError:
            return await interaction.response.send_message(embed=error_embed("Invalid ID", "Provide a valid message ID."), ephemeral=True)
        row = await self.bot.db.fetchone("SELECT * FROM giveaways WHERE guild_id = ? AND message_id = ?", (interaction.guild_id, mid))
        if not row:
            return await interaction.response.send_message(embed=error_embed("Not Found", "No giveaway found with that message ID."), ephemeral=True)
        if row["id"] in self._tasks:
            self._tasks[row["id"]].cancel()
            self._tasks.pop(row["id"], None)
        await self.bot.db.execute("DELETE FROM giveaway_entries WHERE giveaway_id = ?", (row["id"],))
        await self.bot.db.execute("DELETE FROM giveaways WHERE id = ?", (row["id"],))
        # Try to edit message
        try:
            channel = interaction.guild.get_channel(int(row["channel_id"])) if interaction.guild else None
            if isinstance(channel, discord.TextChannel):
                msg = await channel.fetch_message(mid)
                await msg.edit(embed=base_embed("🎉 Giveaway Cancelled", f"Prize: **{row['prize']}**\nThis giveaway was cancelled."), view=None)
        except Exception:
            pass
        await interaction.response.send_message(embed=success_embed("Giveaway Cancelled", "The giveaway has been cancelled."), ephemeral=True)

    @giveaway.command(name="list", description="List active giveaways in this server.")
    @guild_only()
    @is_admin()
    @app_commands.checks.cooldown(3, 10.0, key=lambda i: (i.guild_id, i.user.id))
    async def list_giveaways(self, interaction: discord.Interaction):
        rows = await self.bot.db.fetchall("SELECT * FROM giveaways WHERE guild_id = ? AND ended = 0 ORDER BY ends_at ASC", (interaction.guild_id,))
        if not rows:
            return await interaction.response.send_message(embed=info_embed("Active Giveaways", "No active giveaways."), ephemeral=True)
        lines = []
        for r in rows[:20]:
            lines.append(f"• **{r['prize']}** — msg `{r['message_id']}` — ends <t:{int(datetime.fromisoformat(r['ends_at']).timestamp())}:R>")
        await interaction.response.send_message(embed=info_embed("Active Giveaways", "\n".join(lines)), ephemeral=True)


async def setup(bot: commands.Bot):
    await bot.add_cog(Giveaways(bot))
