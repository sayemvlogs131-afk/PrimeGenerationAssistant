from __future__ import annotations

import logging

import discord
from discord import app_commands
from discord.ext import commands

from config import settings
from utils.checks import guild_only, is_admin
from utils.embeds import error_embed, info_embed, success_embed, warning_embed

log = logging.getLogger("prime-bot")


def _is_config_admin(interaction: discord.Interaction) -> bool:
    if not interaction.guild or not isinstance(interaction.user, discord.Member):
        return False
    perms = interaction.user.guild_permissions
    return bool(
        perms.administrator
        or perms.manage_guild
        or (settings.owner_id and interaction.user.id == settings.owner_id)
    )


class ConfigGroup(app_commands.Group):
    def __init__(self):
        super().__init__(name="config", description="View and manage server configuration for ᴘʀɪᴍᴇ ɢᴇɴᴇʀᴀᴛɪᴏɴ ᴀssɪsᴛᴀɴᴛ.")


class Configuration(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    config = ConfigGroup()

    @config.command(name="view", description="View the current server configuration.")
    @guild_only()
    @is_admin()
    @app_commands.checks.cooldown(3, 10.0, key=lambda i: (i.guild_id, i.user.id))
    async def config_view(self, interaction: discord.Interaction):
        s = await self.bot.db.get_guild_settings(interaction.guild_id)  # type: ignore
        g = interaction.guild
        assert g

        def ch(cid):
            return f"<#{cid}>" if cid else "`Not set`"

        def role(rid):
            return f"<@&{rid}>" if rid else "`Not set`"

        def onoff(v):
            return "`Enabled`" if v else "`Disabled`"

        embed = info_embed("Server Configuration", f"Configuration overview for **{g.name}**.")
        embed.add_field(name="Welcome", value=f"Status: {onoff(s.get('welcome_enabled'))}\nChannel: {ch(s.get('welcome_channel_id'))}", inline=True)
        embed.add_field(name="Farewell", value=f"Status: {onoff(s.get('farewell_enabled'))}\nChannel: {ch(s.get('farewell_channel_id'))}", inline=True)
        embed.add_field(name="Logging", value=(
            f"Default: {ch(s.get('log_channel_id'))}\n"
            f"Mod: {ch(s.get('modlog_channel_id'))}\n"
            f"Messages: {ch(s.get('message_log_channel_id'))}\n"
            f"Members: {ch(s.get('member_log_channel_id'))}\n"
            f"Server: {ch(s.get('server_log_channel_id'))}"
        ), inline=False)
        embed.add_field(name="Tickets", value=(
            f"Category: {ch(s.get('ticket_category_id'))}\n"
            f"Log: {ch(s.get('ticket_log_channel_id'))}\n"
            f"Staff Role: {role(s.get('ticket_staff_role_id'))}"
        ), inline=True)
        embed.add_field(name="Autorole", value=f"Status: {onoff(s.get('autorole_enabled'))}", inline=True)
        embed.add_field(name="Levels", value=(
            f"Status: {onoff(s.get('level_enabled'))}\n"
            f"Announce: {ch(s.get('level_announce_channel_id'))}\n"
            f"Cooldown: `{s.get('level_cooldown_seconds', 60)}s`\n"
            f"XP: `{s.get('level_min_xp',15)}-{s.get('level_max_xp',25)}`"
        ), inline=True)
        embed.add_field(name="Automod", value=(
            f"Status: {onoff(s.get('automod_enabled'))}\n"
            f"Spam: {onoff(s.get('automod_spam_enabled'))} | Mentions: {onoff(s.get('automod_mentions_enabled'))}\n"
            f"Invites: {onoff(s.get('automod_invites_enabled'))} | Links: {onoff(s.get('automod_links_enabled'))}\n"
            f"Bad words: {onoff(s.get('automod_badwords_enabled'))} | Duplicates: {onoff(s.get('automod_duplicate_enabled'))}\n"
            f"Caps: {onoff(s.get('automod_caps_enabled'))}\n"
            f"Action: `{s.get('automod_action','warn')}` | Raid: {onoff(s.get('raid_protection_enabled'))}"
        ), inline=False)
        embed.add_field(name="Suggestions", value=f"Channel: {ch(s.get('suggest_channel_id'))}", inline=True)
        embed.add_field(name="Updates", value=(
            f"Channel: {ch(s.get('update_channel_id'))}\n"
            f"Last announced: `{s.get('update_last_version') or 'Not yet'}`"
        ), inline=True)
        embed.set_thumbnail(url=g.icon.url if g.icon else None)
        await interaction.response.send_message(embed=embed, ephemeral=True)

    @config.command(name="reset", description="Reset a specific configuration section (requires confirmation).")
    @app_commands.describe(section="Which section to reset")
    @app_commands.choices(section=[
        app_commands.Choice(name="Welcome", value="welcome"),
        app_commands.Choice(name="Farewell", value="farewell"),
        app_commands.Choice(name="Logging", value="logging"),
        app_commands.Choice(name="Tickets", value="tickets"),
        app_commands.Choice(name="Levels", value="levels"),
        app_commands.Choice(name="Automod", value="automod"),
        app_commands.Choice(name="Suggestions", value="suggestions"),
    ])
    @guild_only()
    @is_admin()
    @app_commands.checks.cooldown(2, 30.0, key=lambda i: (i.guild_id, i.user.id))
    async def config_reset(self, interaction: discord.Interaction, section: app_commands.Choice[str]):
        view = ConfirmResetView(self.bot, interaction.user.id, section.value)
        embed = warning_embed(
            "Confirm Reset",
            f"Are you sure you want to reset the **{section.name}** configuration?\nThis will clear that section's settings. This action cannot be undone."
        )
        await interaction.response.send_message(embed=embed, view=view, ephemeral=True)

    @config.command(name="set-log-channel", description="Set the default log channel (used as fallback).")
    @app_commands.describe(channel="Channel to use for default logs")
    @guild_only()
    @is_admin()
    @app_commands.checks.cooldown(3, 10.0, key=lambda i: (i.guild_id, i.user.id))
    async def set_log_channel(self, interaction: discord.Interaction, channel: discord.TextChannel):
        await self.bot.db.set_guild_setting(interaction.guild_id, "log_channel_id", channel.id)
        await interaction.response.send_message(embed=success_embed("Log Channel Set", f"Default log channel set to {channel.mention}."), ephemeral=True)

    @config.command(name="set-modlog-channel", description="Set the moderation log channel.")
    @app_commands.describe(channel="Channel to use for moderation logs")
    @guild_only()
    @is_admin()
    @app_commands.checks.cooldown(3, 10.0, key=lambda i: (i.guild_id, i.user.id))
    async def set_modlog_channel(self, interaction: discord.Interaction, channel: discord.TextChannel):
        await self.bot.db.set_guild_setting(interaction.guild_id, "modlog_channel_id", channel.id)
        await interaction.response.send_message(embed=success_embed("Mod Log Channel Set", f"Moderation log channel set to {channel.mention}."), ephemeral=True)

    @config.command(name="set-message-log-channel", description="Set the message log channel.")
    @app_commands.describe(channel="Channel to use for message edit/delete logs")
    @guild_only()
    @is_admin()
    @app_commands.checks.cooldown(3, 10.0, key=lambda i: (i.guild_id, i.user.id))
    async def set_message_log_channel(self, interaction: discord.Interaction, channel: discord.TextChannel):
        await self.bot.db.set_guild_setting(interaction.guild_id, "message_log_channel_id", channel.id)
        await interaction.response.send_message(embed=success_embed("Message Log Channel Set", f"Message log channel set to {channel.mention}."), ephemeral=True)

    @config.command(name="set-member-log-channel", description="Set the member log channel.")
    @app_commands.describe(channel="Channel to use for join/leave/role logs")
    @guild_only()
    @is_admin()
    @app_commands.checks.cooldown(3, 10.0, key=lambda i: (i.guild_id, i.user.id))
    async def set_member_log_channel(self, interaction: discord.Interaction, channel: discord.TextChannel):
        await self.bot.db.set_guild_setting(interaction.guild_id, "member_log_channel_id", channel.id)
        await interaction.response.send_message(embed=success_embed("Member Log Channel Set", f"Member log channel set to {channel.mention}."), ephemeral=True)

    @config.command(name="set-server-log-channel", description="Set the server log channel.")
    @app_commands.describe(channel="Channel to use for channel/role/server logs")
    @guild_only()
    @is_admin()
    @app_commands.checks.cooldown(3, 10.0, key=lambda i: (i.guild_id, i.user.id))
    async def set_server_log_channel(self, interaction: discord.Interaction, channel: discord.TextChannel):
        await self.bot.db.set_guild_setting(interaction.guild_id, "server_log_channel_id", channel.id)
        await interaction.response.send_message(embed=success_embed("Server Log Channel Set", f"Server log channel set to {channel.mention}."), ephemeral=True)


class ConfirmResetView(discord.ui.View):
    DEFAULTS = {
        "welcome": {"welcome_enabled": 0, "welcome_channel_id": None, "welcome_message": None},
        "farewell": {"farewell_enabled": 0, "farewell_channel_id": None, "farewell_message": None},
        "logging": {"log_channel_id": None, "modlog_channel_id": None, "message_log_channel_id": None, "member_log_channel_id": None, "server_log_channel_id": None},
        "tickets": {"ticket_category_id": None, "ticket_log_channel_id": None, "ticket_staff_role_id": None, "ticket_panel_message_id": None, "ticket_panel_channel_id": None, "ticket_transcript_channel_id": None},
        "levels": {"level_enabled": 1, "level_announce_channel_id": None, "level_cooldown_seconds": 60, "level_min_xp": 15, "level_max_xp": 25},
        "automod": {"automod_enabled": 0, "automod_spam_enabled": 1, "automod_mentions_enabled": 1, "automod_invites_enabled": 1, "automod_links_enabled": 0, "automod_badwords_enabled": 1, "automod_caps_enabled": 0, "automod_duplicate_enabled": 1, "automod_mention_limit": 5, "automod_spam_messages": 5, "automod_spam_seconds": 7, "automod_duplicate_messages": 3, "automod_action": "warn", "raid_protection_enabled": 0},
        "suggestions": {"suggest_channel_id": None},
    }

    def __init__(self, bot: commands.Bot, author_id: int, section: str):
        super().__init__(timeout=30)
        self.bot = bot
        self.author_id = author_id
        self.section = section

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.author_id:
            await interaction.response.send_message(embed=error_embed("Not Allowed", "Only the command user can confirm this action."), ephemeral=True)
            return False
        if not _is_config_admin(interaction):
            await interaction.response.send_message(embed=error_embed("Not Allowed", "You no longer have permission to manage server configuration."), ephemeral=True)
            return False
        return True

    @discord.ui.button(label="Confirm Reset", style=discord.ButtonStyle.danger)
    async def confirm(self, interaction: discord.Interaction, button: discord.ui.Button):
        gid = interaction.guild_id
        if not gid:
            return await interaction.response.send_message(embed=error_embed("Unavailable", "This action must be used in a server."), ephemeral=True)
        values = self.DEFAULTS.get(self.section)
        if not values:
            return await interaction.response.send_message(embed=error_embed("Invalid Section", "Unknown configuration section."), ephemeral=True)
        try:
            await self.bot.db.set_guild_settings(gid, dict(values))
        except Exception:
            log.exception("Failed to reset config section %s for guild %s", self.section, gid)
            return await interaction.response.send_message(embed=error_embed("Reset Failed", "I couldn't reset that configuration section. Please try again."), ephemeral=True)
        for child in self.children:
            child.disabled = True
        await interaction.response.edit_message(embed=success_embed("Configuration Reset", f"The **{self.section}** configuration has been reset."), view=self)
        self.stop()

    @discord.ui.button(label="Cancel", style=discord.ButtonStyle.secondary)
    async def cancel(self, interaction: discord.Interaction, button: discord.ui.Button):
        for child in self.children:
            child.disabled = True
        await interaction.response.edit_message(embed=info_embed("Cancelled", "No changes were made."), view=self)
        self.stop()


async def setup(bot: commands.Bot):
    await bot.add_cog(Configuration(bot))
