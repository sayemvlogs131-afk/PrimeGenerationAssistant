from __future__ import annotations

import discord
from discord.ext import commands

from utils.embeds import base_embed
from utils.helpers import shorten
from utils.logging_utils import send_log


class Logging(commands.Cog):
    """Server logging listeners."""

    def __init__(self, bot: commands.Bot):
        self.bot = bot

    def _base(self, title: str, description: str = "", color: int | None = None) -> discord.Embed:
        e = base_embed(title, description, color=color)
        return e

    # -------- member events --------
    @commands.Cog.listener()
    async def on_member_join(self, member: discord.Member):
        e = self._base("📥 Member Joined", f"{member.mention} **{member}**", color=0x2ECC71)
        e.add_field(name="User ID", value=str(member.id), inline=True)
        e.add_field(name="Account Created", value=f"<t:{int(member.created_at.timestamp())}:R>", inline=True)
        e.add_field(name="Member Count", value=str(member.guild.member_count or len(member.guild.members)), inline=True)
        e.set_thumbnail(url=member.display_avatar.url)
        await send_log(self.bot, member.guild, "member", e)

    @commands.Cog.listener()
    async def on_member_remove(self, member: discord.Member):
        e = self._base("📤 Member Left", f"**{member}** (`{member.id}`)", color=0xE67E22)
        e.add_field(name="Mention", value=member.mention, inline=True)
        e.add_field(name="Member Count", value=str(member.guild.member_count or len(member.guild.members)), inline=True)
        roles = [r.mention for r in member.roles if r.name != "@everyone"]
        if roles:
            e.add_field(name="Roles", value=", ".join(roles[:20])[:1000], inline=False)
        e.set_thumbnail(url=member.display_avatar.url)
        await send_log(self.bot, member.guild, "member", e)

    @commands.Cog.listener()
    async def on_member_update(self, before: discord.Member, after: discord.Member):
        # Nickname change
        if before.nick != after.nick:
            e = self._base("✏️ Nickname Changed", f"{after.mention} **{after}**")
            e.add_field(name="Before", value=before.nick or before.name, inline=True)
            e.add_field(name="After", value=after.nick or after.name, inline=True)
            await send_log(self.bot, after.guild, "member", e)

        # Role changes
        if before.roles != after.roles:
            before_set = {r.id for r in before.roles}
            after_set = {r.id for r in after.roles}
            added = [r for r in after.roles if r.id not in before_set and r.name != "@everyone"]
            removed = [r for r in before.roles if r.id not in after_set and r.name != "@everyone"]
            if added:
                e = self._base("➕ Role Added", f"{after.mention} received role(s)", color=0x2ECC71)
                e.add_field(name="Roles Added", value=", ".join(r.mention for r in added)[:1000], inline=False)
                await send_log(self.bot, after.guild, "member", e)
            if removed:
                e = self._base("➖ Role Removed", f"{after.mention} lost role(s)", color=0xE74C3C)
                e.add_field(name="Roles Removed", value=", ".join(r.mention for r in removed)[:1000], inline=False)
                await send_log(self.bot, after.guild, "member", e)

        # Timeout changes
        if before.timed_out_until != after.timed_out_until:
            if after.timed_out_until:
                e = self._base("⏳ Member Timed Out", f"{after.mention} was timed out.", color=0xF39C12)
                e.add_field(name="Until", value=f"<t:{int(after.timed_out_until.timestamp())}:F> (<t:{int(after.timed_out_until.timestamp())}:R>)", inline=False)
            else:
                e = self._base("✅ Timeout Removed", f"{after.mention} timeout was removed.", color=0x2ECC71)
            await send_log(self.bot, after.guild, "mod", e)

    # -------- message events --------
    @commands.Cog.listener()
    async def on_message_edit(self, before: discord.Message, after: discord.Message):
        if not after.guild or after.author.bot:
            return
        if before.content == after.content:
            return
        e = self._base("📝 Message Edited", f"Message edited in {after.channel.mention}", color=0x3498DB)
        e.add_field(name="Author", value=f"{after.author.mention} (`{after.author.id}`)", inline=True)
        e.add_field(name="Message", value=f"[Jump to message]({after.jump_url})", inline=True)
        e.add_field(name="Before", value=shorten(before.content or "[no content]", 1000) or "[no content]", inline=False)
        e.add_field(name="After", value=shorten(after.content or "[no content]", 1000) or "[no content]", inline=False)
        await send_log(self.bot, after.guild, "message", e)

    @commands.Cog.listener()
    async def on_message_delete(self, message: discord.Message):
        if not message.guild or message.author.bot:
            return
        e = self._base("🗑️ Message Deleted", f"Message deleted in {message.channel.mention}", color=0xE74C3C)
        e.add_field(name="Author", value=f"{message.author.mention} (`{message.author.id}`)", inline=True)
        e.add_field(name="Channel", value=message.channel.mention, inline=True)
        content = message.content or "[no text content]"
        e.add_field(name="Content", value=shorten(content, 1000), inline=False)
        if message.attachments:
            e.add_field(name="Attachments", value="\n".join(a.filename for a in message.attachments[:5])[:1000], inline=False)
        await send_log(self.bot, message.guild, "message", e)

    @commands.Cog.listener()
    async def on_bulk_message_delete(self, messages: list[discord.Message]):
        if not messages:
            return
        guild = messages[0].guild
        if not guild:
            return
        channel = messages[0].channel
        e = self._base("🧹 Bulk Messages Deleted", f"**{len(messages)}** messages deleted in {getattr(channel, 'mention', '#unknown')}", color=0xE74C3C)
        await send_log(self.bot, guild, "message", e)

    # -------- moderation/server events --------
    @commands.Cog.listener()
    async def on_member_ban(self, guild: discord.Guild, user: discord.User | discord.Member):
        e = self._base("🔨 Member Banned", f"**{user}** (`{user.id}`) was banned.", color=0xE74C3C)
        e.set_thumbnail(url=user.display_avatar.url)
        await send_log(self.bot, guild, "mod", e)

    @commands.Cog.listener()
    async def on_member_unban(self, guild: discord.Guild, user: discord.User):
        e = self._base("♻️ Member Unbanned", f"**{user}** (`{user.id}`) was unbanned.", color=0x2ECC71)
        e.set_thumbnail(url=user.display_avatar.url)
        await send_log(self.bot, guild, "mod", e)

    @commands.Cog.listener()
    async def on_guild_channel_create(self, channel: discord.abc.GuildChannel):
        e = self._base("📁 Channel Created", f"Channel created: {getattr(channel, 'mention', channel.name)} (`{channel.type}`)", color=0x2ECC71)
        await send_log(self.bot, channel.guild, "server", e)

    @commands.Cog.listener()
    async def on_guild_channel_delete(self, channel: discord.abc.GuildChannel):
        e = self._base("🗂️ Channel Deleted", f"Channel deleted: **#{channel.name}** (`{channel.type}`)", color=0xE74C3C)
        await send_log(self.bot, channel.guild, "server", e)

    @commands.Cog.listener()
    async def on_guild_channel_update(self, before: discord.abc.GuildChannel, after: discord.abc.GuildChannel):
        changes = []
        if before.name != after.name:
            changes.append(f"Name: `{before.name}` → `{after.name}`")
        if isinstance(before, discord.TextChannel) and isinstance(after, discord.TextChannel):
            if before.topic != after.topic:
                changes.append("Topic updated")
            if before.slowmode_delay != after.slowmode_delay:
                changes.append(f"Slowmode: `{before.slowmode_delay}s` → `{after.slowmode_delay}s`")
        if not changes:
            return
        e = self._base("⚙️ Channel Updated", f"Channel updated: {getattr(after, 'mention', after.name)}", color=0x3498DB)
        e.add_field(name="Changes", value="\n".join(changes)[:1000], inline=False)
        await send_log(self.bot, after.guild, "server", e)

    @commands.Cog.listener()
    async def on_guild_role_create(self, role: discord.Role):
        e = self._base("🎭 Role Created", f"Role created: {role.mention}", color=0x2ECC71)
        await send_log(self.bot, role.guild, "server", e)

    @commands.Cog.listener()
    async def on_guild_role_delete(self, role: discord.Role):
        e = self._base("🎭 Role Deleted", f"Role deleted: **{role.name}** (`{role.id}`)", color=0xE74C3C)
        await send_log(self.bot, role.guild, "server", e)

    @commands.Cog.listener()
    async def on_voice_state_update(self, member: discord.Member, before: discord.VoiceState, after: discord.VoiceState):
        if before.channel == after.channel:
            return
        if before.channel is None and after.channel is not None:
            e = self._base("🔊 Voice Join", f"{member.mention} joined {after.channel.mention}", color=0x2ECC71)
        elif before.channel is not None and after.channel is None:
            e = self._base("🔇 Voice Leave", f"{member.mention} left {before.channel.mention}", color=0xE67E22)
        else:
            e = self._base("🔁 Voice Move", f"{member.mention} moved voice channels", color=0x3498DB)
            e.add_field(name="From", value=before.channel.mention if before.channel else "None", inline=True)
            e.add_field(name="To", value=after.channel.mention if after.channel else "None", inline=True)
        e.add_field(name="Member", value=f"{member} (`{member.id}`)", inline=False)
        await send_log(self.bot, member.guild, "member", e)


async def setup(bot: commands.Bot):
    await bot.add_cog(Logging(bot))
