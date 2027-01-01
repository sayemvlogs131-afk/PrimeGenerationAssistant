from __future__ import annotations

import asyncio
import io
import logging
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
from utils.helpers import safe_filename
from utils.logging_utils import send_log

log = logging.getLogger("prime-bot")

TICKET_PANEL_CUSTOM_ID = "pg:ticket:open"
MAX_TRANSCRIPT_MESSAGES = 5000
MAX_TRANSCRIPT_CHARS = 1_500_000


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
        await self.bot.db.set_guild_settings(
            gid,
            {
                "ticket_category_id": category.id,
                "ticket_log_channel_id": log_channel.id,
                "ticket_staff_role_id": staff_role.id,
            },
        )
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
        try:
            await self.bot.db.set_guild_settings(
                interaction.guild_id,
                {"ticket_panel_channel_id": channel.id, "ticket_panel_message_id": msg.id},
            )
        except Exception:
            log.exception("Failed to save ticket panel settings for guild %s", interaction.guild_id)
            try:
                await msg.delete()
            except Exception:
                pass
            return await interaction.response.send_message(embed=error_embed("Panel Not Saved", "I couldn't save the ticket panel settings. Please try again."), ephemeral=True)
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
        if existing:
            ch = None
            existing_channel_id = existing["channel_id"]
            if existing_channel_id:
                ch = guild.get_channel(int(existing_channel_id))
                if ch is None:
                    try:
                        ch = await guild.fetch_channel(int(existing_channel_id))
                    except discord.NotFound:
                        ch = None
                    except Exception:
                        return await interaction.response.send_message(embed=warning_embed("Ticket Already Open", "You already have an open ticket."), ephemeral=True)
            if ch is not None:
                mention = getattr(ch, "mention", f"<#{existing_channel_id}>")
                return await interaction.response.send_message(embed=warning_embed("Ticket Already Open", f"You already have an open ticket: {mention}"), ephemeral=True)
            # The channel for this ticket no longer exists; close the stale record
            # so the member can open a fresh ticket.
            await self.bot.db.execute(
                "UPDATE tickets SET status = 'closed', closed_at = ? WHERE id = ? AND status = 'open'",
                (datetime.now(UTC).isoformat(), existing["id"]),
            )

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
        try:
            channel = await guild.create_text_channel(name=name, category=category, overwrites=overwrites, topic=topic, reason=f"Ticket opened by {interaction.user}")
        except discord.HTTPException as exc:
            log.warning("Could not create ticket channel in guild %s: %s", guild.id, exc)
            return await interaction.followup.send(embed=error_embed("Ticket Creation Failed", "I couldn't create your ticket channel. Please try again later."), ephemeral=True)

        ticket_id: int | None = None
        try:
            cur = await self.bot.db.execute(
                "INSERT INTO tickets (guild_id, channel_id, owner_id, ticket_number, status, created_at, topic) VALUES (?, ?, ?, ?, 'open', ?, ?)",
                (guild.id, channel.id, interaction.user.id, number, datetime.now(UTC).isoformat(), topic),
            )
            ticket_id = int(getattr(cur, "lastrowid", 0) or 0) or None
            if ticket_id is None:
                row = await self.bot.db.fetchone("SELECT id FROM tickets WHERE channel_id = ?", (channel.id,))
                ticket_id = int(row["id"]) if row else None
            if ticket_id:
                await self.bot.db.execute("INSERT OR IGNORE INTO ticket_members (ticket_id, user_id) VALUES (?, ?)", (ticket_id, interaction.user.id))
            embed = base_embed(f"Ticket #{number:04d}", f"Hello {interaction.user.mention}, thank you for contacting **{guild.name}** support.\n\nPlease describe your issue clearly. A staff member will assist you shortly.")
            embed.add_field(name="Opened by", value=interaction.user.mention, inline=True)
            embed.add_field(name="Status", value="Open", inline=True)
            await channel.send(content=f"{interaction.user.mention}" + (f" | {staff_role.mention}" if staff_role else ""), embed=embed, view=TicketCloseView())
        except Exception:
            log.exception("Failed to finish creating ticket in guild %s", guild.id)
            if ticket_id:
                try:
                    await self.bot.db.execute("DELETE FROM ticket_members WHERE ticket_id = ?", (ticket_id,))
                    await self.bot.db.execute("DELETE FROM tickets WHERE id = ? AND channel_id = ?", (ticket_id, channel.id))
                except Exception:
                    log.exception("Failed to roll back ticket record %s", ticket_id)
            try:
                await channel.delete(reason="Ticket setup failed")
            except Exception:
                pass
            concurrent = await self.bot.db.fetchone(
                "SELECT channel_id FROM tickets WHERE guild_id = ? AND owner_id = ? AND status = 'open'",
                (guild.id, interaction.user.id),
            )
            if concurrent:
                ch2 = guild.get_channel(int(concurrent["channel_id"])) if concurrent["channel_id"] else None
                text = f"You already have an open ticket: {ch2.mention}" if ch2 is not None else "You already have an open ticket."
                return await interaction.followup.send(embed=warning_embed("Ticket Already Open", text), ephemeral=True)
            return await interaction.followup.send(embed=error_embed("Ticket Creation Failed", "I couldn't create your ticket right now. Please try again later."), ephemeral=True)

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
        if row["status"] != "open":
            return await interaction.response.send_message(embed=warning_embed("Ticket Closed", "This ticket is closed. Reopen it before claiming."), ephemeral=True)
        s = await self.bot.db.get_guild_settings(interaction.guild.id)
        if not self._is_staff(interaction.user, s.get("ticket_staff_role_id")):
            return await interaction.response.send_message(embed=error_embed("No Permission", "Only staff can claim tickets."), ephemeral=True)
        if row["claimed_by"]:
            return await interaction.response.send_message(embed=warning_embed("Already Claimed", f"This ticket is already claimed by <@{row['claimed_by']}>."), ephemeral=True)
        cur = await self.bot.db.execute(
            "UPDATE tickets SET claimed_by = ? WHERE id = ? AND (claimed_by IS NULL OR claimed_by = 0)",
            (interaction.user.id, row["id"]),
        )
        if getattr(cur, "rowcount", 1) == 0:
            fresh = await self.bot.db.fetchone("SELECT claimed_by FROM tickets WHERE id = ?", (row["id"],))
            who = fresh["claimed_by"] if fresh else None
            detail = f"This ticket is already claimed by <@{who}>." if who else "This ticket is already claimed."
            return await interaction.response.send_message(embed=warning_embed("Already Claimed", detail), ephemeral=True)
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
        channel = interaction.channel
        if not isinstance(channel, discord.TextChannel):
            return await interaction.response.send_message(embed=error_embed("Invalid Channel", "Use this in a ticket channel."), ephemeral=True)

        await interaction.response.send_message(embed=info_embed("Closing Ticket", "This ticket will be closed in 5 seconds..."))
        await asyncio.sleep(5)
        try:
            await channel.edit(name=f"closed-{int(row['ticket_number']):04d}", reason=f"Ticket closed by {interaction.user}")
            owner = interaction.guild.get_member(int(row["owner_id"]))
            if owner:
                await channel.set_permissions(owner, send_messages=False, view_channel=True, reason="Ticket closed")
        except Exception:
            log.exception("Failed to close ticket channel %s", channel.id)
            try:
                await interaction.followup.send(embed=error_embed("Close Failed", "I couldn't update the ticket channel. Please check my permissions and try again."), ephemeral=True)
            except Exception:
                pass
            return

        await self.bot.db.execute(
            "UPDATE tickets SET status = 'closed', closed_at = ? WHERE id = ? AND status = 'open'",
            (datetime.now(UTC).isoformat(), row["id"]),
        )
        try:
            await channel.send(embed=success_embed("Ticket Closed", f"Closed by {interaction.user.mention}. Use `/ticket reopen` to reopen or `/ticket transcript` to save a transcript."))
        except Exception:
            log.warning("Could not announce ticket close in channel %s", channel.id)
        log_embed = base_embed("🔒 Ticket Closed", f"Ticket **#{int(row['ticket_number']):04d}** closed by {interaction.user.mention}.")
        await self._log_ticket(interaction.guild, log_embed)

    @ticket.command(name="close", description="Close the current ticket.")
    @guild_only()
    @app_commands.checks.cooldown(3, 10.0, key=lambda i: (i.guild_id, i.user.id))
    async def close_cmd(self, interaction: discord.Interaction):
        await self.handle_close_ticket(interaction)

    @ticket.command(name="reopen", description="Reopen the current closed ticket.")
    @guild_only()
    @app_commands.checks.cooldown(3, 10.0, key=lambda i: (i.guild_id, i.user.id))
    async def reopen(self, interaction: discord.Interaction):
        if not interaction.guild or not isinstance(interaction.user, discord.Member):
            return await interaction.response.send_message(embed=error_embed("Server Only", "Use this in a server."), ephemeral=True)
        s = await self.bot.db.get_guild_settings(interaction.guild.id)
        if not self._is_staff(interaction.user, s.get("ticket_staff_role_id")):
            return await interaction.response.send_message(embed=error_embed("No Permission", "Only ticket staff can reopen tickets."), ephemeral=True)
        if not isinstance(interaction.channel, discord.TextChannel):
            return await interaction.response.send_message(embed=error_embed("Server Only", "Use this in a ticket channel."), ephemeral=True)
        row = await self._get_ticket_by_channel(interaction.channel.id)
        if not row:
            return await interaction.response.send_message(embed=error_embed("Not a Ticket", "This channel is not a ticket."), ephemeral=True)
        if row["status"] != "closed":
            return await interaction.response.send_message(embed=warning_embed("Not Closed", "This ticket is not closed."), ephemeral=True)
        other = await self.bot.db.fetchone(
            "SELECT id FROM tickets WHERE guild_id = ? AND owner_id = ? AND status = 'open' AND id != ?",
            (interaction.guild.id, int(row["owner_id"]), row["id"]),
        )
        if other:
            return await interaction.response.send_message(embed=warning_embed("Owner Already Has Open Ticket", "This ticket's owner already has another open ticket. Close that one first."), ephemeral=True)
        owner = interaction.guild.get_member(int(row["owner_id"]))
        try:
            if owner:
                await interaction.channel.set_permissions(owner, view_channel=True, send_messages=True, read_message_history=True, reason="Ticket reopened")
            await interaction.channel.edit(name=f"ticket-{int(row['ticket_number']):04d}", reason=f"Ticket reopened by {interaction.user}")
        except Exception:
            log.exception("Failed to reopen ticket channel %s", interaction.channel.id)
            return await interaction.response.send_message(embed=error_embed("Reopen Failed", "I couldn't update the ticket channel. Please check my permissions and try again."), ephemeral=True)
        await self.bot.db.execute("UPDATE tickets SET status = 'open', closed_at = NULL WHERE id = ?", (row["id"],))
        await interaction.response.send_message(embed=success_embed("Ticket Reopened", "This ticket has been reopened."))

    @ticket.command(name="claim", description="Claim the current ticket (staff only).")
    @guild_only()
    @app_commands.checks.cooldown(3, 10.0, key=lambda i: (i.guild_id, i.user.id))
    async def claim_cmd(self, interaction: discord.Interaction):
        await self.handle_claim_ticket(interaction)

    @ticket.command(name="add", description="Add a member to the current ticket.")
    @app_commands.describe(member="Member to add")
    @guild_only()
    @app_commands.checks.cooldown(3, 10.0, key=lambda i: (i.guild_id, i.user.id))
    async def add_member(self, interaction: discord.Interaction, member: discord.Member):
        if not interaction.guild or not isinstance(interaction.user, discord.Member):
            return await interaction.response.send_message(embed=error_embed("Server Only", "Use this in a server."), ephemeral=True)
        s = await self.bot.db.get_guild_settings(interaction.guild.id)
        if not self._is_staff(interaction.user, s.get("ticket_staff_role_id")):
            return await interaction.response.send_message(embed=error_embed("No Permission", "Only ticket staff can add members."), ephemeral=True)
        if not isinstance(interaction.channel, discord.TextChannel):
            return await interaction.response.send_message(embed=error_embed("Invalid Channel", "Use this in a ticket channel."), ephemeral=True)
        row = await self._get_ticket_by_channel(interaction.channel.id)
        if not row:
            return await interaction.response.send_message(embed=error_embed("Not a Ticket", "This channel is not a ticket."), ephemeral=True)
        if row["status"] != "open":
            return await interaction.response.send_message(embed=warning_embed("Ticket Closed", "Reopen the ticket before adding members."), ephemeral=True)
        await interaction.channel.set_permissions(member, view_channel=True, send_messages=True, read_message_history=True, reason=f"Added to ticket by {interaction.user}")
        await self.bot.db.execute("INSERT OR IGNORE INTO ticket_members (ticket_id, user_id) VALUES (?, ?)", (row["id"], member.id))
        await interaction.response.send_message(embed=success_embed("Member Added", f"{member.mention} has been added to this ticket."))

    @ticket.command(name="remove", description="Remove a member from the current ticket.")
    @app_commands.describe(member="Member to remove")
    @guild_only()
    @app_commands.checks.cooldown(2, 15.0, key=lambda i: (i.guild_id, i.user.id))
    async def remove_member(self, interaction: discord.Interaction, member: discord.Member):
        if not interaction.guild or not isinstance(interaction.user, discord.Member):
            return await interaction.response.send_message(embed=error_embed("Server Only", "Use this in a server."), ephemeral=True)
        s = await self.bot.db.get_guild_settings(interaction.guild.id)
        if not self._is_staff(interaction.user, s.get("ticket_staff_role_id")):
            return await interaction.response.send_message(embed=error_embed("No Permission", "Only ticket staff can remove members."), ephemeral=True)
        if not isinstance(interaction.channel, discord.TextChannel):
            return await interaction.response.send_message(embed=error_embed("Invalid Channel", "Use this in a ticket channel."), ephemeral=True)
        row = await self._get_ticket_by_channel(interaction.channel.id)
        if not row:
            return await interaction.response.send_message(embed=error_embed("Not a Ticket", "This channel is not a ticket."), ephemeral=True)
        if row["status"] != "open":
            return await interaction.response.send_message(embed=warning_embed("Ticket Closed", "Reopen the ticket before removing members."), ephemeral=True)
        if int(member.id) == int(row["owner_id"]):
            return await interaction.response.send_message(embed=warning_embed("Cannot Remove Owner", "The ticket owner cannot be removed from their own ticket."), ephemeral=True)
        await interaction.channel.set_permissions(member, overwrite=None, reason=f"Removed from ticket by {interaction.user}")
        await self.bot.db.execute("DELETE FROM ticket_members WHERE ticket_id = ? AND user_id = ?", (row["id"], member.id))
        await interaction.response.send_message(embed=success_embed("Member Removed", f"{member.mention} has been removed from this ticket."))

    @ticket.command(name="transcript", description="Generate a transcript for the current ticket.")
    @guild_only()
    @app_commands.checks.cooldown(3, 10.0, key=lambda i: (i.guild_id, i.user.id))
    async def transcript(self, interaction: discord.Interaction):
        if not interaction.guild or not isinstance(interaction.user, discord.Member):
            return await interaction.response.send_message(embed=error_embed("Server Only", "Use this in a server."), ephemeral=True)
        s = await self.bot.db.get_guild_settings(interaction.guild.id)
        if not self._is_staff(interaction.user, s.get("ticket_staff_role_id")):
            return await interaction.response.send_message(embed=error_embed("No Permission", "Only ticket staff can generate transcripts."), ephemeral=True)
        channel = interaction.channel
        if not isinstance(channel, (discord.TextChannel, discord.Thread)):
            return await interaction.response.send_message(embed=error_embed("Invalid Channel", "Use this in a ticket channel."), ephemeral=True)
        row = await self._get_ticket_by_channel(channel.id)
        if not row:
            return await interaction.response.send_message(embed=error_embed("Not a Ticket", "This channel is not a ticket."), ephemeral=True)
        await interaction.response.defer(ephemeral=True, thinking=True)

        # Read the most recent messages and present them oldest-first.
        newest_lines: list[str] = []
        total_chars = 0
        truncated = False
        async for msg in channel.history(limit=MAX_TRANSCRIPT_MESSAGES, oldest_first=False):
            ts = msg.created_at.strftime("%Y-%m-%d %H:%M:%S UTC")
            author = f"{msg.author} ({msg.author.id})"
            content = msg.content or ""
            attachments = " ".join(a.url for a in msg.attachments)
            line = f"[{ts}] {author}: {content}"
            if attachments:
                line += f"\n  Attachments: {attachments}"
            for emb in msg.embeds:
                if emb.title or emb.description:
                    line += f"\n  [Embed] {emb.title or ''} {(emb.description or '')[:200]}"
            if total_chars + len(line) + 1 > MAX_TRANSCRIPT_CHARS:
                truncated = True
                break
            newest_lines.append(line)
            total_chars += len(line) + 1
        if len(newest_lines) >= MAX_TRANSCRIPT_MESSAGES:
            truncated = True
        messages = list(reversed(newest_lines))

        header = [
            f"Transcript for ticket #{int(row['ticket_number']):04d}",
            f"Guild: {interaction.guild.name} ({interaction.guild.id})",
            f"Channel: {channel.name} ({channel.id})",
            f"Owner ID: {row['owner_id']}",
            f"Created: {row['created_at']}",
            f"Closed: {row['closed_at'] or 'N/A'}",
        ]
        if truncated:
            header.append("Note: transcript truncated to the most recent messages.")
        header += ["=" * 60, ""]
        text = "\n".join(header + messages) if messages else "\n".join(header + ["No messages found."])
        filename = safe_filename(f"transcript-ticket-{int(row['ticket_number']):04d}.txt")
        data = io.BytesIO(text.encode("utf-8"))
        file = discord.File(data, filename=filename)
        await interaction.followup.send(embed=success_embed("Transcript Generated", f"Transcript created for ticket `#{int(row['ticket_number']):04d}`."), file=file, ephemeral=True)

        # Post the transcript to the configured transcript channel, falling back
        # to the ticket log channel.
        target_id = s.get("ticket_transcript_channel_id") or s.get("ticket_log_channel_id")
        if target_id:
            log_channel = interaction.guild.get_channel(int(target_id))
            if log_channel is None:
                try:
                    log_channel = await interaction.guild.fetch_channel(int(target_id))
                except Exception:
                    log_channel = None
            if log_channel is not None and hasattr(log_channel, "send"):
                data2 = io.BytesIO(text.encode("utf-8"))
                try:
                    await log_channel.send(embed=info_embed("Ticket Transcript", f"Transcript for ticket `#{int(row['ticket_number']):04d}` (#{channel.name})."), file=discord.File(data2, filename=filename))
                except Exception:
                    log.warning("Could not post ticket transcript to channel %s", target_id, exc_info=True)


async def setup(bot: commands.Bot):
    await bot.add_cog(Tickets(bot))
