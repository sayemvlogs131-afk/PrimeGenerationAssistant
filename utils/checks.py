from __future__ import annotations

import discord
from discord import app_commands

from config import ALLOWED_GUILD_ID, settings


def is_owner():
    async def predicate(interaction: discord.Interaction) -> bool:
        if settings.owner_id and interaction.user.id == settings.owner_id:
            return True
        # Fallback to application owner if configured
        app = interaction.client.application
        if app and app.owner and interaction.user.id == app.owner.id:
            return True
        raise app_commands.CheckFailure("This command is restricted to the bot owner.")
    return app_commands.check(predicate)


def is_admin():
    async def predicate(interaction: discord.Interaction) -> bool:
        if not interaction.guild or not isinstance(interaction.user, discord.Member):
            raise app_commands.CheckFailure("This command can only be used in a server.")
        perms = interaction.user.guild_permissions
        if perms.administrator or perms.manage_guild or (settings.owner_id and interaction.user.id == settings.owner_id):
            return True
        raise app_commands.CheckFailure("You need Administrator or Manage Server permission to use this command.")
    return app_commands.check(predicate)


def is_mod():
    async def predicate(interaction: discord.Interaction) -> bool:
        if not interaction.guild or not isinstance(interaction.user, discord.Member):
            raise app_commands.CheckFailure("This command can only be used in a server.")
        p = interaction.user.guild_permissions
        allowed = (
            p.administrator or p.moderate_members or p.kick_members or p.ban_members or p.manage_messages
            or (settings.owner_id and interaction.user.id == settings.owner_id)
        )
        if allowed:
            return True
        raise app_commands.CheckFailure("You need moderator permissions to use this command.")
    return app_commands.check(predicate)


def has_permissions(**required: bool):
    """Require specific Discord permissions for a command.

    Owners and server administrators bypass the check (matching Discord's
    behaviour). Use this instead of the broader :func:`is_mod` for commands
    that need a particular permission.
    """
    names = [name for name, needed in required.items() if needed]

    async def predicate(interaction: discord.Interaction) -> bool:
        if not interaction.guild or not isinstance(interaction.user, discord.Member):
            raise app_commands.CheckFailure("This command can only be used in a server.")
        if settings.owner_id and interaction.user.id == settings.owner_id:
            return True
        perms = interaction.user.guild_permissions
        if perms.administrator:
            return True
        missing = [
            name.replace("_", " ").title()
            for name in names
            if not getattr(perms, name, False)
        ]
        if missing:
            raise app_commands.CheckFailure(
                f"You need the {', '.join(missing)} permission to use this command."
            )
        return True

    return app_commands.check(predicate)


def guild_only():
    async def predicate(interaction: discord.Interaction) -> bool:
        if not interaction.guild:
            raise app_commands.CheckFailure("This command can only be used inside a server.")
        if ALLOWED_GUILD_ID and interaction.guild_id != ALLOWED_GUILD_ID:
            raise app_commands.CheckFailure("This bot is configured for ᴘʀɪᴍᴇ ɢᴇɴᴇʀᴀᴛɪᴏɴ only.")
        return True
    return app_commands.check(predicate)
