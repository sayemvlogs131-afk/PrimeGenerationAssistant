from __future__ import annotations

import discord
from discord import app_commands
from discord.ext import commands

from config import ALLOWED_GUILD_ID
from utils.checks import guild_only, is_admin
from utils.embeds import base_embed, error_embed, success_embed

MAX_MESSAGE_LENGTH = 1500


def render_template(text: str, member: discord.Member) -> str:
    guild = member.guild
    return (
        text.replace("{user}", member.mention)
        .replace("{username}", str(member))
        .replace("{server}", guild.name)
        .replace("{member_count}", str(guild.member_count or len(guild.members)))
        .replace("{user_id}", str(member.id))
    )


class Welcome(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    welcome = app_commands.Group(name="welcome", description="Configure welcome messages.")
    farewell = app_commands.Group(name="farewell", description="Configure farewell messages.")

    @welcome.command(name="setup", description="Enable welcome messages and set a channel.")
    @app_commands.describe(channel="Channel for welcome messages", message="Custom message (supports {user} {username} {server} {member_count} {user_id})")
    @guild_only()
    @is_admin()
    @app_commands.checks.cooldown(2, 10.0, key=lambda i: (i.guild_id, i.user.id))
    async def welcome_setup(self, interaction: discord.Interaction, channel: discord.TextChannel, message: str | None = None):
        gid = interaction.guild_id
        assert gid
        if message is not None and len(message) > MAX_MESSAGE_LENGTH:
            return await interaction.response.send_message(embed=error_embed("Too Long", "Welcome message must be 1500 characters or less."), ephemeral=True)
        values: dict[str, object] = {"welcome_enabled": 1, "welcome_channel_id": channel.id}
        if message:
            values["welcome_message"] = message
        await self.bot.db.set_guild_settings(gid, values)
        await interaction.response.send_message(embed=success_embed("Welcome Configured", f"Welcome messages enabled in {channel.mention}."), ephemeral=True)

    @welcome.command(name="disable", description="Disable welcome messages.")
    @guild_only()
    @is_admin()
    @app_commands.checks.cooldown(3, 10.0, key=lambda i: (i.guild_id, i.user.id))
    async def welcome_disable(self, interaction: discord.Interaction):
        await self.bot.db.set_guild_setting(interaction.guild_id, "welcome_enabled", 0)
        await interaction.response.send_message(embed=success_embed("Welcome Disabled", "Welcome messages have been disabled."), ephemeral=True)

    @welcome.command(name="channel", description="Set the welcome channel.")
    @app_commands.describe(channel="Channel for welcome messages")
    @guild_only()
    @is_admin()
    @app_commands.checks.cooldown(3, 10.0, key=lambda i: (i.guild_id, i.user.id))
    async def welcome_channel(self, interaction: discord.Interaction, channel: discord.TextChannel):
        await self.bot.db.set_guild_settings(interaction.guild_id, {"welcome_channel_id": channel.id, "welcome_enabled": 1})
        await interaction.response.send_message(embed=success_embed("Welcome Channel Set", f"Welcome channel set to {channel.mention}. Welcome messages are enabled."), ephemeral=True)

    @welcome.command(name="message", description="Set the welcome message template.")
    @app_commands.describe(message="Template using {user} {username} {server} {member_count} {user_id}")
    @guild_only()
    @is_admin()
    @app_commands.checks.cooldown(3, 10.0, key=lambda i: (i.guild_id, i.user.id))
    async def welcome_message(self, interaction: discord.Interaction, message: str):
        if len(message) > MAX_MESSAGE_LENGTH:
            return await interaction.response.send_message(embed=error_embed("Too Long", "Welcome message must be 1500 characters or less."), ephemeral=True)
        await self.bot.db.set_guild_setting(interaction.guild_id, "welcome_message", message)
        await interaction.response.send_message(embed=success_embed("Welcome Message Set", "Welcome message template updated.\n\nPreview placeholders: `{user} {username} {server} {member_count} {user_id}`"), ephemeral=True)

    @welcome.command(name="test", description="Send a test welcome message.")
    @guild_only()
    @is_admin()
    @app_commands.checks.cooldown(3, 10.0, key=lambda i: (i.guild_id, i.user.id))
    async def welcome_test(self, interaction: discord.Interaction):
        if not isinstance(interaction.user, discord.Member):
            return await interaction.response.send_message(embed=error_embed("Server Only", "Use this in a server."), ephemeral=True)
        await interaction.response.defer(ephemeral=True)
        ok, detail = await self._send_welcome(interaction.user, test=True)
        embed = success_embed("Test Sent", detail) if ok else error_embed("Test Failed", detail)
        await interaction.followup.send(embed=embed, ephemeral=True)

    @farewell.command(name="setup", description="Enable farewell messages and set a channel.")
    @app_commands.describe(channel="Channel for farewell messages", message="Custom message")
    @guild_only()
    @is_admin()
    @app_commands.checks.cooldown(2, 10.0, key=lambda i: (i.guild_id, i.user.id))
    async def farewell_setup(self, interaction: discord.Interaction, channel: discord.TextChannel, message: str | None = None):
        gid = interaction.guild_id
        assert gid
        if message is not None and len(message) > MAX_MESSAGE_LENGTH:
            return await interaction.response.send_message(embed=error_embed("Too Long", "Farewell message must be 1500 characters or less."), ephemeral=True)
        values: dict[str, object] = {"farewell_enabled": 1, "farewell_channel_id": channel.id}
        if message:
            values["farewell_message"] = message
        await self.bot.db.set_guild_settings(gid, values)
        await interaction.response.send_message(embed=success_embed("Farewell Configured", f"Farewell messages enabled in {channel.mention}."), ephemeral=True)

    @farewell.command(name="disable", description="Disable farewell messages.")
    @guild_only()
    @is_admin()
    @app_commands.checks.cooldown(3, 10.0, key=lambda i: (i.guild_id, i.user.id))
    async def farewell_disable(self, interaction: discord.Interaction):
        await self.bot.db.set_guild_setting(interaction.guild_id, "farewell_enabled", 0)
        await interaction.response.send_message(embed=success_embed("Farewell Disabled", "Farewell messages have been disabled."), ephemeral=True)

    @farewell.command(name="channel", description="Set the farewell channel.")
    @app_commands.describe(channel="Channel for farewell messages")
    @guild_only()
    @is_admin()
    @app_commands.checks.cooldown(3, 10.0, key=lambda i: (i.guild_id, i.user.id))
    async def farewell_channel_cmd(self, interaction: discord.Interaction, channel: discord.TextChannel):
        await self.bot.db.set_guild_settings(interaction.guild_id, {"farewell_channel_id": channel.id, "farewell_enabled": 1})
        await interaction.response.send_message(embed=success_embed("Farewell Channel Set", f"Farewell channel set to {channel.mention}. Farewell messages are enabled."), ephemeral=True)

    @farewell.command(name="message", description="Set the farewell message template.")
    @app_commands.describe(message="Template using {user} {username} {server} {member_count} {user_id}")
    @guild_only()
    @is_admin()
    @app_commands.checks.cooldown(3, 10.0, key=lambda i: (i.guild_id, i.user.id))
    async def farewell_message_cmd(self, interaction: discord.Interaction, message: str):
        if len(message) > MAX_MESSAGE_LENGTH:
            return await interaction.response.send_message(embed=error_embed("Too Long", "Message must be 1500 characters or less."), ephemeral=True)
        await self.bot.db.set_guild_setting(interaction.guild_id, "farewell_message", message)
        await interaction.response.send_message(embed=success_embed("Farewell Message Set", "Farewell message template updated."), ephemeral=True)

    @farewell.command(name="test", description="Send a test farewell message.")
    @guild_only()
    @is_admin()
    @app_commands.checks.cooldown(3, 10.0, key=lambda i: (i.guild_id, i.user.id))
    async def farewell_test(self, interaction: discord.Interaction):
        if not isinstance(interaction.user, discord.Member):
            return await interaction.response.send_message(embed=error_embed("Server Only", "Use this in a server."), ephemeral=True)
        await interaction.response.defer(ephemeral=True)
        ok, detail = await self._send_farewell(interaction.user, test=True)
        embed = success_embed("Test Sent", detail) if ok else error_embed("Test Failed", detail)
        await interaction.followup.send(embed=embed, ephemeral=True)

    async def _send_welcome(self, member: discord.Member, test: bool = False) -> tuple[bool, str]:
        s = await self.bot.db.get_guild_settings(member.guild.id)
        if not test and not s.get("welcome_enabled"):
            return False, "Welcome is disabled."
        channel_id = s.get("welcome_channel_id")
        if not channel_id:
            return False, "No welcome channel is configured. Use `/setup` or `/welcome setup`."
        channel = member.guild.get_channel(int(channel_id))
        if not isinstance(channel, (discord.TextChannel, discord.Thread)):
            try:
                fetched = await member.guild.fetch_channel(int(channel_id))
            except Exception:
                fetched = None
            channel = fetched if isinstance(fetched, (discord.TextChannel, discord.Thread)) else None
        if not isinstance(channel, (discord.TextChannel, discord.Thread)):
            return False, f"Configured welcome channel (<#{int(channel_id)}>) was not found or is not a text channel."
        template = s.get("welcome_message") or "Hey {user}, welcome to **{server}**! You're member **#{member_count}**. Glad to have you here."
        text = render_template(template, member)
        embed = base_embed(f"👋  Welcome to {member.guild.name}!", text, color=0x5865F2)
        embed.add_field(name="🎉 New Member", value=f"{member.mention}\n`{member}`", inline=True)
        embed.add_field(name="📅 Account Created", value=f"<t:{int(member.created_at.timestamp())}:R>", inline=True)
        embed.add_field(name="👥 Member Count", value=str(member.guild.member_count or len(member.guild.members)), inline=True)
        embed.add_field(name="✨ Make Yourself at Home", value="Read the rules, grab your roles, and enjoy your stay!", inline=False)
        embed.set_thumbnail(url=member.display_avatar.url)
        if member.guild.icon:
            embed.set_author(name=f"{member.guild.name}", icon_url=member.guild.icon.url)
        try:
            await channel.send(content=member.mention if not test else None, embed=embed)
            return True, f"Welcome message sent to {channel.mention}."
        except discord.Forbidden:
            return False, f"I don't have permission to send messages in {channel.mention}. Check View Channel / Send Messages / Embed Links."
        except Exception as exc:
            return False, f"Failed to send welcome message: {exc}"

    async def _send_farewell(self, member: discord.Member, test: bool = False) -> tuple[bool, str]:
        s = await self.bot.db.get_guild_settings(member.guild.id)
        if not test and not s.get("farewell_enabled"):
            return False, "Farewell is disabled."
        channel_id = s.get("farewell_channel_id")
        if not channel_id:
            return False, "No farewell channel is configured. Use `/farewell setup`."
        channel = member.guild.get_channel(int(channel_id))
        if not isinstance(channel, (discord.TextChannel, discord.Thread)):
            try:
                fetched = await member.guild.fetch_channel(int(channel_id))
            except Exception:
                fetched = None
            channel = fetched if isinstance(fetched, (discord.TextChannel, discord.Thread)) else None
        if not isinstance(channel, (discord.TextChannel, discord.Thread)):
            return False, f"Configured farewell channel (<#{int(channel_id)}>) was not found or is not a text channel."
        template = s.get("farewell_message") or "**{username}** has left **{server}**. We now have **{member_count}** members."
        text = render_template(template, member)
        embed = base_embed("👋  Goodbye", text, color=0x95A5A6)
        embed.add_field(name="📤 User", value=f"`{member}`", inline=True)
        embed.add_field(name="👥 Member Count", value=str(member.guild.member_count or len(member.guild.members)), inline=True)
        embed.set_thumbnail(url=member.display_avatar.url)
        if member.guild.icon:
            embed.set_author(name=f"{member.guild.name}", icon_url=member.guild.icon.url)
        try:
            await channel.send(embed=embed)
            return True, f"Farewell message sent to {channel.mention}."
        except discord.Forbidden:
            return False, f"I don't have permission to send messages in {channel.mention}. Check View Channel / Send Messages / Embed Links."
        except Exception as exc:
            return False, f"Failed to send farewell message: {exc}"

    @commands.Cog.listener()
    async def on_member_join(self, member: discord.Member):
        if ALLOWED_GUILD_ID and member.guild.id != ALLOWED_GUILD_ID:
            return
        await self._send_welcome(member)

    @commands.Cog.listener()
    async def on_member_remove(self, member: discord.Member):
        if ALLOWED_GUILD_ID and member.guild.id != ALLOWED_GUILD_ID:
            return
        await self._send_farewell(member)


async def setup(bot: commands.Bot):
    await bot.add_cog(Welcome(bot))
