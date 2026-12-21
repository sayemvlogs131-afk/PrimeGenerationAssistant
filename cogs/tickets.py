from __future__ import annotations

import asyncio
import io
from datetime import UTC, datetime

import discord
from discord import app_commands
from discord.ext import commands

from utils.checks import guild_only, is_admin, is_mod
from utils.embeds import (
    base_embed,
    error_embed,
    info_embed,
    success_embed,
    warning_embed,
)
from utils.helpers import safe_filename
from utils.logging_utils import send_log

TICKET_PANEL_CUSTOM_ID = "pg:ticket:open"


class TicketOpenView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(label="Open Ticket", style=discord.ButtonStyle.primary, emoji="🎫", custom_id=TICKET_PANEL_CUSTOM_ID)
    async def open_ticket(self, interaction: discord.Interaction, button: discord.ui.Button):
        bot = interaction.client
        cog = bot.get_cog("Tickets")
        if cog is None:
            return await interaction.response.send_message(embed=error_embed("Unavailable", "Ticket system is not loaded."), ephemeral=True)
        await cog.handle_open_ticket(interaction)  # type: ignore


class TicketCloseView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(label="Close Ticket", style=discord.ButtonStyle.danger, emoji="🔒", custom_id="pg:ticket:close")
    async def close(self, interaction: discord.Interaction, button: discord.ui.Button):
        cog = interaction.client.get_cog("Tickets")
        if cog:
            await cog.handle_close_ticket(interaction)  # type: ignore

    @discord.ui.button(label="Claim Ticket", style=discord.ButtonStyle.secondary, emoji="🙋", custom_id="pg:ticket:claim")
    async def claim(self, interaction: discord.Interaction, button: discord.ui.Button):
        cog = interaction.client.get_cog("Tickets")
        if cog:
            await cog.handle_claim_ticket(interaction)  # type: ignore


class Tickets(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self._registered_persistent = False

    async def cog_load(self):
        if not self._registered_persistent:
            self.bot.add_view(TicketOpenView())
            self.bot.add_view(TicketCloseView())
            self._registered_persistent = True

    ticket = app_commands.Group(name="ticket", description="Ticket system commands.")

    async def _get_ticket_by_channel(self, channel_id: int):
        return await self.bot.db.fetchone("SELECT * FROM tickets WHERE channel_id = ?", (channel_id,))

    def _is_staff(self, member: discord.Member, staff_role_id: int | None) -> bool:
        p = member.guild_permissions
        if p.administrator or p.manage_guild or p.manage_channels:
            return True
        return bool(staff_role_id and any(r.id == staff_role_id for r in member.roles))

    async def _log_ticket(self, guild: discord.Guild, embed: discord.Embed):
        await send_log(self.bot, guild, "ticket", embed)

    @ticket.command(name="setup", description="Configure the ticket system.")
    @app_commands.describe(category="Category where ticket channels will be created", log_channel="Channel for ticket logs", staff_role="Role that can manage tickets")
    @guild_only()
    @is_admin()
    @app_commands.checks.cooldown(2, 10.0, key=lambda i: (i.guild_id, i.user.id))
    async def setup(self, interaction: discord.Interaction, category: discord.CategoryChannel, log_channel: discord.TextChannel, staff_role: discord.Role):
        gid = interaction.guild_id
        assert gid
        await self.bot.db.set_guild_setting(gid, "ticket_category_id", category.id)
        await self.bot.db.set_guild_setting(gid, "ticket_log_channel_id", log_channel.id)
        await self.bot.db.set_guild_setting(gid, "ticket_staff_role_id", staff_role.id)
        await interaction.response.send_message(embed=success_embed("Ticket System Configured", f"Category: {category.mention}\nLog: {log_channel.mention}\nStaff Role: {staff_role.mention}\n\nUse `/ticket panel` to post a ticket panel."), ephemeral=True)

    @ticket.command(name="panel", description="Post a ticket creation panel in a channel.")
    @app_commands.describe(channel="Channel to post the panel in", title="Panel title", description="Panel description")
    @guild_only()
    @is_admin()
    @app_commands.checks.cooldown(2, 10.0, key=lambda i: (i.guild_id, i.user.id))
    async def panel(self, interaction: discord.Interaction, channel: discord.TextChannel, title: str = "ᴘʀɪᴍᴇ ɢᴇɴᴇʀᴀᴛɪᴏɴ Support", description: str = "Need help? Click the button below to open a private support ticket."):
        embed = base_embed(title, description)
        embed.add_field(name="How it works", value="• Click **Open Ticket**\n• A private channel will be created\n• Staff will assist you\n• Please be respectful and patient", inline=False)
        embed.set_footer(text="ᴘʀɪᴍᴇ ɢᴇɴᴇʀᴀᴛɪᴏɴ ᴀssɪsᴛᴀɴᴛ • Ticket System")
        msg = await channel.send(embed=embed, view=TicketOpenView())
        await self.bot.db.set_guild_setting(interaction.guild_id, "ticket_panel_channel_id", channel.id)
        await self.bot.db.set_guild_setting(interaction.guild_id, "ticket_panel_message_id", msg.id)
        await interaction.response.send_message(embed=success_embed("Ticket Panel Posted", f"Panel posted in {channel.mention}."), ephemeral=True)

    async def handle_open_ticket(self, interaction: discord.Interaction):
        if not interaction.guild or not isinstance(interaction.user, discord.Member):
            return await interaction.response.send_message(embed=error_embed("Server Only", "Tickets can only be used in the server."), ephemeral=True)
        guild = interaction.guild
        s = await self.bot.db.get_guild_settings(guild.id)
        category_id = s.get("ticket_category_id")
        staff_role_id = s.get("ticket_staff_role_id")
        if not category_id:
            return await interaction.response.send_message(embed=error_embed("Not Configured", "Ticket system is not configured yet. Ask an admin to run `/ticket setup`."), ephemeral=True)

        # Prevent duplicate open tickets for the user
        existing = await self.bot.db.fetchone(
            "SELECT * FROM tickets WHERE guild_id = ? AND owner_id = ? AND status = 'open'",
            (guild.id, interaction.user.id),
        )
        if existing and existing["channel_id"]:
            ch = guild.get_channel(int(existing["channel_id"]))
            if ch:
                return await interaction.response.send_message(embed=warning_embed("Ticket Already Open", f"You already have an open ticket: {ch.mention}"), ephemeral=True)

        category = guild.get_channel(int(category_id))
        if not isinstance(category, discord.CategoryChannel):
            return await interaction.response.send_message(embed=error_embed("Invalid Category", "Configured ticket category no longer exists."), ephemeral=True)

        await interaction.response.defer(ephemeral=True, thinking=True)
        number = await self.bot.db.inc_ticket_counter(guild.id)
        name = f"ticket-{number:04d}"
        overwrites = {
            guild.default_role: discord.PermissionOverwrite(view_channel=False),
            interaction.user: discord.PermissionOverwrite(view_channel=True, send_messages=True, read_message_history=True, attach_files=True, embed_links=True),
            guild.me: discord.PermissionOverwrite(view_channel=True, send_messages=True, read_message_history=True, manage_channels=True, manage_messages=True),
        }
        staff_role = guild.get_role(int(staff_role_id)) if staff_role_id else None
        if staff_role:
            overwrites[staff_role] = discord.PermissionOverwrite(view_channel=True, send_messages=True, read_message_history=True, attach_files=True, embed_links=True)

        topic = f"Ticket #{number} for {interaction.user} ({interaction.user.id})"
        channel = await guild.create_text_channel(name=name, category=category, overwrites=overwrites, topic=topic, reason=f"Ticket opened by {interaction.user}")

        await self.bot.db.execute(
            "INSERT INTO tickets (guild_id, channel_id, owner_id, ticket_number, status, created_at, topic) VALUES (?, ?, ?, ?, 'open', ?, ?)",
            (guild.id, channel.id, interaction.user.id, number, datetime.now(UTC).isoformat(), topic),
        )
        row = await self.bot.db.fetchone("SELECT id FROM tickets WHERE channel_id = ?", (channel.id,))
        ticket_id = int(row["id"]) if row else None
        if ticket_id:
            await self.bot.db.execute("INSERT OR IGNORE INTO ticket_members (ticket_id, user_id) VALUES (?, ?)", (ticket_id, interaction.user.id))

        embed = base_embed(f"Ticket #{number:04d}", f"Hello {interaction.user.mention}, thank you for contacting **{guild.name}** support.\n\nPlease describe your issue clearly. A staff member will assist you shortly.")
        embed.add_field(name="Opened by", value=interaction.user.mention, inline=True)
        embed.add_field(name="Status", value="Open", inline=True)
        await channel.send(content=f"{interaction.user.mention}" + (f" | {staff_role.mention}" if staff_role else ""), embed=embed, view=TicketCloseView())

        await interaction.followup.send(embed=success_embed("Ticket Created", f"Your ticket has been created: {channel.mention}"), ephemeral=True)

        log_embed = base_embed("🎫 Ticket Opened", f"Ticket **#{number:04d}** created by {interaction.user.mention}.")
        log_embed.add_field(name="Channel", value=channel.mention, inline=True)
        log_embed.add_field(name="User", value=f"{interaction.user} (`{interaction.user.id}`)", inline=True)
        await self._log_ticket(guild, log_embed)

    async def handle_claim_ticket(self, interaction: discord.Interaction):
        if not interaction.guild or not isinstance(interaction.user, discord.Member):
            return await interaction.response.send_message(embed=error_embed("Server Only", "Use this in a server."), ephemeral=True)
        row = await self._get_ticket_by_channel(interaction.channel_id)
        if not row:
            return await interaction.response.send_message(embed=error_embed("Not a Ticket", "This channel is not a ticket."), ephemeral=True)
        s = await self.bot.db.get_guild_settings(interaction.guild.id)
        if not self._is_staff(interaction.user, s.get("ticket_staff_role_id")):
            return await interaction.response.send_message(embed=error_embed("No Permission", "Only staff can claim tickets."), ephemeral=True)
        if row["claimed_by"]:
            return await interaction.response.send_message(embed=warning_embed("Already Claimed", f"This ticket is already claimed by <@{row['claimed_by']}>."), ephemeral=True)
        await self.bot.db.execute("UPDATE tickets SET claimed_by = ? WHERE id = ?", (interaction.user.id, row["id"]))
        await interaction.response.send_message(embed=success_embed("Ticket Claimed", f"This ticket is now claimed by {interaction.user.mention}."))

    async def handle_close_ticket(self, interaction: discord.Interaction):
        if not interaction.guild or not isinstance(interaction.user, discord.Member):
            return await interaction.response.send_message(embed=error_embed("Server Only", "Use this in a server."), ephemeral=True)
        row = await self._get_ticket_by_channel(interaction.channel_id)
        if not row:
            return await interaction.response.send_message(embed=error_embed("Not a Ticket", "This channel is not a ticket."), ephemeral=True)
        s = await self.bot.db.get_guild_settings(interaction.guild.id)
        is_owner = int(row["owner_id"]) == interaction.user.id
        is_staff = self._is_staff(interaction.user, s.get("ticket_staff_role_id"))
        if not (is_owner or is_staff):
            return await interaction.response.send_message(embed=error_embed("No Permission", "Only the ticket owner or staff can close this ticket."), ephemeral=True)
        if row["status"] == "closed":
            return await interaction.response.send_message(embed=warning_embed("Already Closed", "This ticket is already closed."), ephemeral=True)

        await interaction.response.send_message(embed=info_embed("Closing Ticket", "This ticket will be closed in 5 seconds..."))
        await self.bot.db.execute("UPDATE tickets SET status = 'closed', closed_at = ? WHERE id = ?", (datetime.now(UTC).isoformat(), row["id"]))
        await asyncio.sleep(5)
        channel = interaction.channel
        if isinstance(channel, discord.TextChannel):
            try:
                await channel.edit(name=f"closed-{row['ticket_number']:04d}", reason=f"Ticket closed by {interaction.user}")
                # remove owner send perms
                owner = interaction.guild.get_member(int(row["owner_id"]))
                if owner:
                    await channel.set_permissions(owner, send_messages=False, view_channel=True, reason="Ticket closed")
                await channel.send(embed=success_embed("Ticket Closed", f"Closed by {interaction.user.mention}. Use `/ticket reopen` to reopen or `/ticket transcript` to save a transcript."))
            except Exception:
                pass
        log_embed = base_embed("🔒 Ticket Closed", f"Ticket **#{row['ticket_number']:04d}** closed by {interaction.user.mention}.")
        await self._log_ticket(interaction.guild, log_embed)

    @ticket.command(name="close", description="Close the current ticket.")
    @guild_only()
    @app_commands.checks.cooldown(3, 10.0, key=lambda i: (i.guild_id, i.user.id))
    async def close_cmd(self, interaction: discord.Interaction):
        await self.handle_close_ticket(interaction)

    @ticket.command(name="reopen", description="Reopen the current closed ticket.")
    @guild_only()
    @is_mod()
    @app_commands.checks.cooldown(3, 10.0, key=lambda i: (i.guild_id, i.user.id))
    async def reopen(self, interaction: discord.Interaction):
        if not interaction.guild or not isinstance(interaction.channel, discord.TextChannel):
            return await interaction.response.send_message(embed=error_embed("Server Only", "Use this in a ticket channel."), ephemeral=True)
        row = await self._get_ticket_by_channel(interaction.channel.id)
        if not row:
            return await interaction.response.send_message(embed=error_embed("Not a Ticket", "This channel is not a ticket."), ephemeral=True)
        if row["status"] != "closed":
            return await interaction.response.send_message(embed=warning_embed("Not Closed", "This ticket is not closed."), ephemeral=True)
        await self.bot.db.execute("UPDATE tickets SET status = 'open', closed_at = NULL WHERE id = ?", (row["id"],))
        owner = interaction.guild.get_member(int(row["owner_id"]))
        if owner:
            await interaction.channel.set_permissions(owner, view_channel=True, send_messages=True, read_message_history=True, reason="Ticket reopened")
        await interaction.channel.edit(name=f"ticket-{row['ticket_number']:04d}", reason=f"Ticket reopened by {interaction.user}")
        await interaction.response.send_message(embed=success_embed("Ticket Reopened", "This ticket has been reopened."))

    @ticket.command(name="claim", description="Claim the current ticket (staff only).")
    @guild_only()
    @app_commands.checks.cooldown(3, 10.0, key=lambda i: (i.guild_id, i.user.id))
    async def claim_cmd(self, interaction: discord.Interaction):
        await self.handle_claim_ticket(interaction)

    @ticket.command(name="add", description="Add a member to the current ticket.")
    @app_commands.describe(member="Member to add")
    @guild_only()
    @is_mod()
    @app_commands.checks.cooldown(3, 10.0, key=lambda i: (i.guild_id, i.user.id))
    async def add_member(self, interaction: discord.Interaction, member: discord.Member):
        if not isinstance(interaction.channel, discord.TextChannel):
            return await interaction.response.send_message(embed=error_embed("Invalid Channel", "Use this in a ticket channel."), ephemeral=True)
        row = await self._get_ticket_by_channel(interaction.channel.id)
        if not row:
            return await interaction.response.send_message(embed=error_embed("Not a Ticket", "This channel is not a ticket."), ephemeral=True)
        await interaction.channel.set_permissions(member, view_channel=True, send_messages=True, read_message_history=True)
        await self.bot.db.execute("INSERT OR IGNORE INTO ticket_members (ticket_id, user_id) VALUES (?, ?)", (row["id"], member.id))
        await interaction.response.send_message(embed=success_embed("Member Added", f"{member.mention} has been added to this ticket."))

    @ticket.command(name="remove", description="Remove a member from the current ticket.")
    @app_commands.describe(member="Member to remove")
    @guild_only()
    @is_mod()
    @app_commands.checks.cooldown(2, 15.0, key=lambda i: (i.guild_id, i.user.id))
    async def remove_member(self, interaction: discord.Interaction, member: discord.Member):
        if not isinstance(interaction.channel, discord.TextChannel):
            return await interaction.response.send_message(embed=error_embed("Invalid Channel", "Use this in a ticket channel."), ephemeral=True)
        row = await self._get_ticket_by_channel(interaction.channel.id)
        if not row:
            return await interaction.response.send_message(embed=error_embed("Not a Ticket", "This channel is not a ticket."), ephemeral=True)
        await interaction.channel.set_permissions(member, overwrite=None)
        await self.bot.db.execute("DELETE FROM ticket_members WHERE ticket_id = ? AND user_id = ?", (row["id"], member.id))
        await interaction.response.send_message(embed=success_embed("Member Removed", f"{member.mention} has been removed from this ticket."))

    @ticket.command(name="transcript", description="Generate a transcript for the current ticket.")
    @guild_only()
    @is_mod()
    @app_commands.checks.cooldown(3, 10.0, key=lambda i: (i.guild_id, i.user.id))
    async def transcript(self, interaction: discord.Interaction):
        if not interaction.guild or not isinstance(interaction.channel, discord.TextChannel):
            return await interaction.response.send_message(embed=error_embed("Invalid Channel", "Use this in a ticket channel."), ephemeral=True)
        row = await self._get_ticket_by_channel(interaction.channel.id)
        if not row:
            return await interaction.response.send_message(embed=error_embed("Not a Ticket", "This channel is not a ticket."), ephemeral=True)
        await interaction.response.defer(ephemeral=True, thinking=True)

        messages = []
        async for msg in interaction.channel.history(limit=500, oldest_first=True):
            ts = msg.created_at.strftime("%Y-%m-%d %H:%M:%S UTC")
            author = f"{msg.author} ({msg.author.id})"
            content = msg.content or ""
            attachments = " ".join(a.url for a in msg.attachments)
            line = f"[{ts}] {author}: {content}"
            if attachments:
                line += f"\n  Attachments: {attachments}"
            for emb in msg.embeds:
                if emb.title or emb.description:
                    line += f"\n  [Embed] {emb.title or ''} { (emb.description or '')[:200] }"
            messages.append(line)

        header = [
            f"Transcript for ticket #{row['ticket_number']:04d}",
            f"Guild: {interaction.guild.name} ({interaction.guild.id})",
            f"Channel: {interaction.channel.name} ({interaction.channel.id})",
            f"Owner ID: {row['owner_id']}",
            f"Created: {row['created_at']}",
            f"Closed: {row['closed_at'] or 'N/A'}",
            "=" * 60,
            "",
        ]
        text = "\n".join(header + messages) if messages else "\n".join(header + ["No messages found."])
        filename = safe_filename(f"transcript-ticket-{row['ticket_number']:04d}.txt")
        data = io.BytesIO(text.encode("utf-8"))
        file = discord.File(data, filename=filename)
        await interaction.followup.send(embed=success_embed("Transcript Generated", f"Transcript created for ticket `#{row['ticket_number']:04d}`."), file=file, ephemeral=True)

        # also log to transcript/log channel if configured
        s = await self.bot.db.get_guild_settings(interaction.guild.id)
        log_channel_id = s.get("ticket_log_channel_id")
        if log_channel_id:
            log_channel = interaction.guild.get_channel(int(log_channel_id))
            if isinstance(log_channel, discord.TextChannel):
                data2 = io.BytesIO(text.encode("utf-8"))
                await log_channel.send(embed=info_embed("Ticket Transcript", f"Transcript for ticket `#{row['ticket_number']:04d}` (#{interaction.channel.name})."), file=discord.File(data2, filename=filename))


async def setup(bot: commands.Bot):
    await bot.add_cog(Tickets(bot))
