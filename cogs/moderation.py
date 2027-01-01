from __future__ import annotations

from datetime import timedelta

import discord
from discord import app_commands
from discord.ext import commands

from utils.checks import guild_only, has_permissions, is_mod
from utils.embeds import (
    error_embed,
    info_embed,
    modlog_embed,
    success_embed,
    warning_embed,
)
from utils.helpers import format_timedelta, parse_duration
from utils.logging_utils import send_log
from utils.permissions import bot_can_moderate, can_moderate


class Moderation(commands.Cog):
    """Moderation commands."""

    def __init__(self, bot: commands.Bot):
        self.bot = bot

    mod = app_commands.Group(name="mod", description="Moderation commands (grouped).")

    async def _send_modlog(self, interaction: discord.Interaction, embed: discord.Embed):
        if interaction.guild:
            await send_log(self.bot, interaction.guild, "mod", embed)

    async def _dm_member(self, member: discord.Member, text: str):
        try:
            await member.send(text)
        except Exception:
            pass

    # ---- /ban ----
    @app_commands.command(name="ban", description="Ban a member from the server.")
    @app_commands.describe(member="Member to ban", reason="Reason for ban", delete_message_days="Delete message history (0-7 days)")
    @guild_only()
    @has_permissions(ban_members=True)
    @app_commands.checks.bot_has_permissions(ban_members=True)
    @app_commands.checks.cooldown(2, 15.0, key=lambda i: (i.guild_id, i.user.id))
    async def ban(self, interaction: discord.Interaction, member: discord.Member, reason: app_commands.Range[str, 1, 512] | None = None, delete_message_days: app_commands.Range[int, 0, 7] = 0):
        assert interaction.guild and isinstance(interaction.user, discord.Member)
        ok, msg = can_moderate(interaction.user, member)
        if not ok:
            return await interaction.response.send_message(embed=error_embed("Cannot Ban", msg), ephemeral=True)
        ok, msg = bot_can_moderate(interaction.guild, member)
        if not ok:
            return await interaction.response.send_message(embed=error_embed("Cannot Ban", msg), ephemeral=True)

        reason = reason or "No reason provided."
        await self._dm_member(member, f"You were banned from **{interaction.guild.name}**. Reason: {reason}")
        await member.ban(reason=f"{interaction.user} | {reason}", delete_message_days=delete_message_days)
        case_id = await self.bot.db.add_mod_case(interaction.guild.id, member.id, interaction.user.id, "ban", reason, {"delete_message_days": delete_message_days})
        embed = modlog_embed(action="Ban", moderator=interaction.user, target=f"{member} ({member.id})", reason=reason, case_id=case_id, extra=f"Deleted {delete_message_days} day(s) of messages.")
        await interaction.response.send_message(embed=success_embed("Member Banned", f"**{member}** has been banned.\nReason: {reason}\nCase ID: `{case_id}`"))
        await self._send_modlog(interaction, embed)

    # ---- /unban ----
    @app_commands.command(name="unban", description="Unban a user by ID or username.")
    @app_commands.describe(user_id="User ID to unban", reason="Reason for unban")
    @guild_only()
    @has_permissions(ban_members=True)
    @app_commands.checks.bot_has_permissions(ban_members=True)
    @app_commands.checks.cooldown(2, 15.0, key=lambda i: (i.guild_id, i.user.id))
    async def unban(self, interaction: discord.Interaction, user_id: str, reason: app_commands.Range[str, 1, 512] | None = None):
        assert interaction.guild and isinstance(interaction.user, discord.Member)
        try:
            uid = int(user_id.strip())
        except ValueError:
            return await interaction.response.send_message(embed=error_embed("Invalid ID", "Please provide a valid user ID."), ephemeral=True)
        try:
            user = await self.bot.fetch_user(uid)
        except Exception:
            return await interaction.response.send_message(embed=error_embed("User Not Found", "Could not find a user with that ID."), ephemeral=True)
        reason = reason or "No reason provided."
        try:
            await interaction.guild.unban(user, reason=f"{interaction.user} | {reason}")
        except discord.NotFound:
            return await interaction.response.send_message(embed=error_embed("Not Banned", "That user is not banned."), ephemeral=True)
        case_id = await self.bot.db.add_mod_case(interaction.guild.id, user.id, interaction.user.id, "unban", reason)
        embed = modlog_embed(action="Unban", moderator=interaction.user, target=f"{user} ({user.id})", reason=reason, case_id=case_id)
        await interaction.response.send_message(embed=success_embed("User Unbanned", f"**{user}** has been unbanned.\nCase ID: `{case_id}`"))
        await self._send_modlog(interaction, embed)

    # ---- /kick ----
    @app_commands.command(name="kick", description="Kick a member from the server.")
    @app_commands.describe(member="Member to kick", reason="Reason for kick")
    @guild_only()
    @has_permissions(kick_members=True)
    @app_commands.checks.bot_has_permissions(kick_members=True)
    @app_commands.checks.cooldown(2, 15.0, key=lambda i: (i.guild_id, i.user.id))
    async def kick(self, interaction: discord.Interaction, member: discord.Member, reason: app_commands.Range[str, 1, 512] | None = None):
        assert interaction.guild and isinstance(interaction.user, discord.Member)
        ok, msg = can_moderate(interaction.user, member)
        if not ok:
            return await interaction.response.send_message(embed=error_embed("Cannot Kick", msg), ephemeral=True)
        ok, msg = bot_can_moderate(interaction.guild, member)
        if not ok:
            return await interaction.response.send_message(embed=error_embed("Cannot Kick", msg), ephemeral=True)
        reason = reason or "No reason provided."
        await self._dm_member(member, f"You were kicked from **{interaction.guild.name}**. Reason: {reason}")
        await member.kick(reason=f"{interaction.user} | {reason}")
        case_id = await self.bot.db.add_mod_case(interaction.guild.id, member.id, interaction.user.id, "kick", reason)
        embed = modlog_embed(action="Kick", moderator=interaction.user, target=f"{member} ({member.id})", reason=reason, case_id=case_id)
        await interaction.response.send_message(embed=success_embed("Member Kicked", f"**{member}** has been kicked.\nReason: {reason}\nCase ID: `{case_id}`"))
        await self._send_modlog(interaction, embed)

    # ---- /timeout ----
    @app_commands.command(name="timeout", description="Timeout a member for a duration (e.g. 10m, 1h, 1d).")
    @app_commands.describe(member="Member to timeout", duration="Duration like 10m, 1h, 2d", reason="Reason")
    @guild_only()
    @has_permissions(moderate_members=True)
    @app_commands.checks.bot_has_permissions(moderate_members=True)
    @app_commands.checks.cooldown(2, 15.0, key=lambda i: (i.guild_id, i.user.id))
    async def timeout(self, interaction: discord.Interaction, member: discord.Member, duration: app_commands.Range[str, 1, 32], reason: app_commands.Range[str, 1, 512] | None = None):
        assert interaction.guild and isinstance(interaction.user, discord.Member)
        ok, msg = can_moderate(interaction.user, member)
        if not ok:
            return await interaction.response.send_message(embed=error_embed("Cannot Timeout", msg), ephemeral=True)
        ok, msg = bot_can_moderate(interaction.guild, member)
        if not ok:
            return await interaction.response.send_message(embed=error_embed("Cannot Timeout", msg), ephemeral=True)
        td = parse_duration(duration)
        if not td:
            return await interaction.response.send_message(embed=error_embed("Invalid Duration", "Use formats like `10m`, `1h`, `2d`, `1d2h30m`."), ephemeral=True)
        if td > timedelta(days=28):
            return await interaction.response.send_message(embed=error_embed("Duration Too Long", "Discord timeouts cannot exceed 28 days."), ephemeral=True)
        reason = reason or "No reason provided."
        await member.timeout(td, reason=f"{interaction.user} | {reason}")
        case_id = await self.bot.db.add_mod_case(interaction.guild.id, member.id, interaction.user.id, "timeout", reason, {"duration": format_timedelta(td)})
        await self._dm_member(member, f"You were timed out in **{interaction.guild.name}** for {format_timedelta(td)}. Reason: {reason}")
        embed = modlog_embed(action="Timeout", moderator=interaction.user, target=f"{member} ({member.id})", reason=reason, case_id=case_id, extra=f"Duration: {format_timedelta(td)}")
        await interaction.response.send_message(embed=success_embed("Member Timed Out", f"**{member}** timed out for **{format_timedelta(td)}**.\nReason: {reason}\nCase ID: `{case_id}`"))
        await self._send_modlog(interaction, embed)

    # ---- /untimeout ----
    @app_commands.command(name="untimeout", description="Remove timeout from a member.")
    @app_commands.describe(member="Member to remove timeout from", reason="Reason")
    @guild_only()
    @has_permissions(moderate_members=True)
    @app_commands.checks.bot_has_permissions(moderate_members=True)
    @app_commands.checks.cooldown(2, 15.0, key=lambda i: (i.guild_id, i.user.id))
    async def untimeout(self, interaction: discord.Interaction, member: discord.Member, reason: app_commands.Range[str, 1, 512] | None = None):
        assert interaction.guild and isinstance(interaction.user, discord.Member)
        ok, msg = can_moderate(interaction.user, member)
        if not ok:
            return await interaction.response.send_message(embed=error_embed("Cannot Untimeout", msg), ephemeral=True)
        ok, msg = bot_can_moderate(interaction.guild, member)
        if not ok:
            return await interaction.response.send_message(embed=error_embed("Cannot Untimeout", msg), ephemeral=True)
        if not member.is_timed_out():
            return await interaction.response.send_message(embed=error_embed("Not Timed Out", "That member is not currently timed out."), ephemeral=True)
        reason = reason or "No reason provided."
        await member.timeout(None, reason=f"{interaction.user} | {reason}")
        case_id = await self.bot.db.add_mod_case(interaction.guild.id, member.id, interaction.user.id, "untimeout", reason)
        embed = modlog_embed(action="Timeout Removed", moderator=interaction.user, target=f"{member} ({member.id})", reason=reason, case_id=case_id)
        await interaction.response.send_message(embed=success_embed("Timeout Removed", f"Timeout removed for **{member}**.\nCase ID: `{case_id}`"))
        await self._send_modlog(interaction, embed)

    # ---- /warn ----
    @app_commands.command(name="warn", description="Warn a member.")
    @app_commands.describe(member="Member to warn", reason="Reason for warning")
    @guild_only()
    @has_permissions(moderate_members=True)
    @app_commands.checks.cooldown(2, 15.0, key=lambda i: (i.guild_id, i.user.id))
    async def warn(self, interaction: discord.Interaction, member: discord.Member, reason: app_commands.Range[str, 1, 512] | None = None):
        assert interaction.guild and isinstance(interaction.user, discord.Member)
        ok, msg = can_moderate(interaction.user, member)
        if not ok:
            return await interaction.response.send_message(embed=error_embed("Cannot Warn", msg), ephemeral=True)
        reason = reason or "No reason provided."
        warn_id = await self.bot.db.add_warning(interaction.guild.id, member.id, interaction.user.id, reason)
        await self._dm_member(member, f"You received a warning in **{interaction.guild.name}**. Reason: {reason}")
        embed = modlog_embed(action="Warn", moderator=interaction.user, target=f"{member} ({member.id})", reason=reason, case_id=warn_id)
        await interaction.response.send_message(embed=success_embed("Member Warned", f"**{member}** has been warned.\nReason: {reason}\nWarning ID: `{warn_id}`"))
        await self._send_modlog(interaction, embed)

    # ---- /warnings ----
    @app_commands.command(name="warnings", description="View warnings for a member.")
    @app_commands.describe(member="Member to view warnings for")
    @guild_only()
    @has_permissions(moderate_members=True)
    @app_commands.checks.cooldown(2, 15.0, key=lambda i: (i.guild_id, i.user.id))
    async def warnings(self, interaction: discord.Interaction, member: discord.Member):
        assert interaction.guild
        rows = await self.bot.db.get_warnings(interaction.guild.id, member.id)
        if not rows:
            return await interaction.response.send_message(embed=info_embed("Warnings", f"**{member}** has no active warnings."), ephemeral=True)
        lines: list[str] = []
        for r in rows[:15]:
            reason = str(r["reason"] or "No reason")
            if len(reason) > 300:
                reason = reason[:299].rstrip() + "…"
            lines.append(f"`#{r['id']}` • Mod: <@{r['moderator_id']}> • {reason}")
        description = "\n".join(lines)
        if len(description) > 3900:
            description = description[:3899].rstrip() + "…"
        if len(rows) > 15:
            extra = f"\n…and {len(rows) - 15} more warning(s)."
            if len(description) + len(extra) <= 4096:
                description += extra
        embed = info_embed(f"Warnings for {member}", description, hero=False)
        embed.set_footer(text=f"{len(rows)} active warning(s) • ᴘʀɪᴍᴇ ɢᴇɴᴇʀᴀᴛɪᴏɴ ᴀssɪsᴛᴀɴᴛ")
        await interaction.response.send_message(embed=embed, ephemeral=True)

    # ---- /clearwarn ----
    @app_commands.command(name="clearwarn", description="Remove a warning by ID.")
    @app_commands.describe(warning_id="Warning ID to remove")
    @guild_only()
    @has_permissions(moderate_members=True)
    @app_commands.checks.cooldown(2, 15.0, key=lambda i: (i.guild_id, i.user.id))
    async def clearwarn(self, interaction: discord.Interaction, warning_id: app_commands.Range[int, 1, 999999999]):
        assert interaction.guild
        ok = await self.bot.db.clear_warning(interaction.guild.id, warning_id)
        if not ok:
            return await interaction.response.send_message(embed=error_embed("Not Found", "No active warning found with that ID."), ephemeral=True)
        await interaction.response.send_message(embed=success_embed("Warning Removed", f"Warning `#{warning_id}` has been removed."), ephemeral=True)

    # ---- /clear ----
    @app_commands.command(name="clear", description="Delete a number of messages from this channel.")
    @app_commands.describe(amount="Number of messages to delete (1-100)", member="Only delete messages from this member (optional)")
    @guild_only()
    @has_permissions(manage_messages=True)
    @app_commands.checks.bot_has_permissions(manage_messages=True, read_message_history=True)
    @app_commands.checks.cooldown(2, 15.0, key=lambda i: (i.guild_id, i.user.id))
    async def clear(self, interaction: discord.Interaction, amount: app_commands.Range[int, 1, 100], member: discord.Member | None = None):
        assert interaction.guild and isinstance(interaction.user, discord.Member)
        channel = interaction.channel
        if not isinstance(channel, (discord.TextChannel, discord.Thread)):
            return await interaction.response.send_message(embed=error_embed("Invalid Channel", "Use this in a server text channel or thread."), ephemeral=True)
        await interaction.response.defer(ephemeral=True, thinking=True)

        def check(m: discord.Message):
            return member is None or m.author.id == member.id

        deleted = await channel.purge(limit=amount, check=check, reason=f"Cleared by {interaction.user}")
        case_id = await self.bot.db.add_mod_case(interaction.guild.id, member.id if member else None, interaction.user.id, "clear", f"Cleared {len(deleted)} messages", {"channel_id": channel.id, "amount": len(deleted)})
        embed = success_embed("Messages Cleared", f"Deleted **{len(deleted)}** message(s) in {channel.mention}." + (f"\nFilter: {member.mention}" if member else ""))
        await interaction.followup.send(embed=embed, ephemeral=True)
        log_embed = modlog_embed(action="Clear Messages", moderator=interaction.user, target=member or channel.mention, reason=f"Cleared {len(deleted)} messages", case_id=case_id, extra=f"Channel: {channel.mention}")
        await send_log(self.bot, interaction.guild, "mod", log_embed)

    # ---- /slowmode ----
    @app_commands.command(name="slowmode", description="Set slowmode for a channel (seconds).")
    @app_commands.describe(seconds="Slowmode delay in seconds (0 to disable)", channel="Channel to update (defaults to current)")
    @guild_only()
    @has_permissions(manage_channels=True)
    @app_commands.checks.bot_has_permissions(manage_channels=True)
    @app_commands.checks.cooldown(2, 10.0, key=lambda i: (i.guild_id, i.user.id))
    async def slowmode(self, interaction: discord.Interaction, seconds: app_commands.Range[int, 0, 21600], channel: discord.TextChannel | None = None):
        assert interaction.guild
        target = channel or interaction.channel
        if not isinstance(target, (discord.TextChannel, discord.Thread)):
            return await interaction.response.send_message(embed=error_embed("Invalid Channel", "Choose a text channel or thread."), ephemeral=True)
        try:
            await target.edit(slowmode_delay=seconds, reason=f"Slowmode set by {interaction.user}")
        except discord.HTTPException as exc:
            return await interaction.response.send_message(embed=error_embed("Update Failed", f"Could not update slowmode: {exc}"), ephemeral=True)
        if seconds == 0:
            msg = f"Slowmode disabled in {target.mention}."
        else:
            msg = f"Slowmode set to **{seconds}s** in {target.mention}."
        await interaction.response.send_message(embed=success_embed("Slowmode Updated", msg), ephemeral=True)

    # ---- /lock ----
    @app_commands.command(name="lock", description="Lock a channel so @everyone cannot send messages.")
    @app_commands.describe(channel="Channel to lock (defaults to current)", reason="Reason")
    @guild_only()
    @has_permissions(manage_channels=True)
    @app_commands.checks.bot_has_permissions(manage_channels=True)
    @app_commands.checks.cooldown(2, 15.0, key=lambda i: (i.guild_id, i.user.id))
    async def lock(self, interaction: discord.Interaction, channel: discord.TextChannel | None = None, reason: str | None = None):
        assert interaction.guild
        target = channel or interaction.channel
        try:
            if isinstance(target, discord.Thread):
                await target.edit(locked=True, reason=f"Locked by {interaction.user}: {reason or 'No reason'}")
            elif isinstance(target, discord.TextChannel):
                overwrite = target.overwrites_for(interaction.guild.default_role)
                overwrite.send_messages = False
                await target.set_permissions(interaction.guild.default_role, overwrite=overwrite, reason=f"Locked by {interaction.user}: {reason or 'No reason'}")
            else:
                return await interaction.response.send_message(embed=error_embed("Invalid Channel", "Choose a text channel or thread."), ephemeral=True)
        except discord.HTTPException as exc:
            return await interaction.response.send_message(embed=error_embed("Lock Failed", f"Could not lock the channel: {exc}"), ephemeral=True)
        await self.bot.db.add_mod_case(interaction.guild.id, None, interaction.user.id, "lock", reason, {"channel_id": target.id})
        await interaction.response.send_message(embed=success_embed("Channel Locked", f"{target.mention} has been locked."))

    # ---- /unlock ----
    @app_commands.command(name="unlock", description="Unlock a channel so @everyone can send messages again.")
    @app_commands.describe(channel="Channel to unlock (defaults to current)", reason="Reason")
    @guild_only()
    @has_permissions(manage_channels=True)
    @app_commands.checks.bot_has_permissions(manage_channels=True)
    @app_commands.checks.cooldown(2, 15.0, key=lambda i: (i.guild_id, i.user.id))
    async def unlock(self, interaction: discord.Interaction, channel: discord.TextChannel | None = None, reason: str | None = None):
        assert interaction.guild
        target = channel or interaction.channel
        try:
            if isinstance(target, discord.Thread):
                await target.edit(locked=False, reason=f"Unlocked by {interaction.user}: {reason or 'No reason'}")
            elif isinstance(target, discord.TextChannel):
                overwrite = target.overwrites_for(interaction.guild.default_role)
                overwrite.send_messages = None
                await target.set_permissions(interaction.guild.default_role, overwrite=overwrite, reason=f"Unlocked by {interaction.user}: {reason or 'No reason'}")
            else:
                return await interaction.response.send_message(embed=error_embed("Invalid Channel", "Choose a text channel or thread."), ephemeral=True)
        except discord.HTTPException as exc:
            return await interaction.response.send_message(embed=error_embed("Unlock Failed", f"Could not unlock the channel: {exc}"), ephemeral=True)
        await self.bot.db.add_mod_case(interaction.guild.id, None, interaction.user.id, "unlock", reason, {"channel_id": target.id})
        await interaction.response.send_message(embed=success_embed("Channel Unlocked", f"{target.mention} has been unlocked."))

    # ---- /nick ----
    @app_commands.command(name="nick", description="Change a member's nickname.")
    @app_commands.describe(member="Member to rename", nickname="New nickname (leave empty to reset)")
    @guild_only()
    @has_permissions(manage_nicknames=True)
    @app_commands.checks.bot_has_permissions(manage_nicknames=True)
    @app_commands.checks.cooldown(2, 10.0, key=lambda i: (i.guild_id, i.user.id))
    async def nick(self, interaction: discord.Interaction, member: discord.Member, nickname: str | None = None):
        assert interaction.guild and isinstance(interaction.user, discord.Member)
        ok, msg = can_moderate(interaction.user, member)
        if not ok:
            return await interaction.response.send_message(embed=error_embed("Cannot Change Nickname", msg), ephemeral=True)
        ok, msg = bot_can_moderate(interaction.guild, member)
        if not ok:
            return await interaction.response.send_message(embed=error_embed("Cannot Change Nickname", msg), ephemeral=True)
        if nickname is not None and len(nickname) > 32:
            return await interaction.response.send_message(embed=error_embed("Nickname Too Long", "Nicknames must be 32 characters or fewer."), ephemeral=True)
        old = member.display_name
        await member.edit(nick=nickname, reason=f"Nickname changed by {interaction.user}")
        await interaction.response.send_message(embed=success_embed("Nickname Updated", f"Changed **{old}** → **{nickname or member.name}**."), ephemeral=True)

    # ---- /role-add ----
    @app_commands.command(name="role-add", description="Add a role to a member.")
    @app_commands.describe(member="Member to give the role to", role="Role to add")
    @guild_only()
    @has_permissions(manage_roles=True)
    @app_commands.checks.bot_has_permissions(manage_roles=True)
    @app_commands.checks.cooldown(2, 10.0, key=lambda i: (i.guild_id, i.user.id))
    async def role_add(self, interaction: discord.Interaction, member: discord.Member, role: discord.Role):
        assert interaction.guild and isinstance(interaction.user, discord.Member)
        ok, msg = can_moderate(interaction.user, member)
        if not ok:
            return await interaction.response.send_message(embed=error_embed("Cannot Manage Member", msg), ephemeral=True)
        ok, msg = bot_can_moderate(interaction.guild, member)
        if not ok:
            return await interaction.response.send_message(embed=error_embed("Cannot Manage Member", msg), ephemeral=True)
        from utils.permissions import bot_can_manage_role, has_hierarchy_permission
        ok, msg = has_hierarchy_permission(interaction.user, role)
        if not ok:
            return await interaction.response.send_message(embed=error_embed("Cannot Manage Role", msg), ephemeral=True)
        ok, msg = bot_can_manage_role(interaction.guild, role)
        if not ok:
            return await interaction.response.send_message(embed=error_embed("Cannot Manage Role", msg), ephemeral=True)
        if role in member.roles:
            return await interaction.response.send_message(embed=warning_embed("Already Has Role", f"{member.mention} already has {role.mention}."), ephemeral=True)
        await member.add_roles(role, reason=f"Role added by {interaction.user}")
        await interaction.response.send_message(embed=success_embed("Role Added", f"Added {role.mention} to {member.mention}."), ephemeral=True)

    # ---- /role-remove ----
    @app_commands.command(name="role-remove", description="Remove a role from a member.")
    @app_commands.describe(member="Member to remove the role from", role="Role to remove")
    @guild_only()
    @has_permissions(manage_roles=True)
    @app_commands.checks.bot_has_permissions(manage_roles=True)
    @app_commands.checks.cooldown(2, 15.0, key=lambda i: (i.guild_id, i.user.id))
    async def role_remove(self, interaction: discord.Interaction, member: discord.Member, role: discord.Role):
        assert interaction.guild and isinstance(interaction.user, discord.Member)
        ok, msg = can_moderate(interaction.user, member)
        if not ok:
            return await interaction.response.send_message(embed=error_embed("Cannot Manage Member", msg), ephemeral=True)
        ok, msg = bot_can_moderate(interaction.guild, member)
        if not ok:
            return await interaction.response.send_message(embed=error_embed("Cannot Manage Member", msg), ephemeral=True)
        from utils.permissions import bot_can_manage_role, has_hierarchy_permission
        ok, msg = has_hierarchy_permission(interaction.user, role)
        if not ok:
            return await interaction.response.send_message(embed=error_embed("Cannot Manage Role", msg), ephemeral=True)
        ok, msg = bot_can_manage_role(interaction.guild, role)
        if not ok:
            return await interaction.response.send_message(embed=error_embed("Cannot Manage Role", msg), ephemeral=True)
        if role not in member.roles:
            return await interaction.response.send_message(embed=warning_embed("Role Not Present", f"{member.mention} does not have {role.mention}."), ephemeral=True)
        await member.remove_roles(role, reason=f"Role removed by {interaction.user}")
        await interaction.response.send_message(embed=success_embed("Role Removed", f"Removed {role.mention} from {member.mention}."), ephemeral=True)

    # ---- /modstats ----
    @app_commands.command(name="modstats", description="Show moderation statistics for this server.")
    @guild_only()
    @is_mod()
    @app_commands.checks.cooldown(3, 10.0, key=lambda i: (i.guild_id, i.user.id))
    async def modstats(self, interaction: discord.Interaction):
        assert interaction.guild
        rows = await self.bot.db.get_mod_stats(interaction.guild.id)
        if not rows:
            return await interaction.response.send_message(embed=info_embed("Moderation Stats", "No moderation actions recorded yet."), ephemeral=True)
        total = sum(int(r["count"]) for r in rows)
        lines = [f"**Total actions:** {total}", ""]
        for r in rows:
            lines.append(f"• **{r['action'].title()}**: {r['count']}")
        embed = info_embed("Moderation Statistics", "\n".join(lines), hero=False)
        await interaction.response.send_message(embed=embed, ephemeral=True)


async def setup(bot: commands.Bot):
    await bot.add_cog(Moderation(bot))
