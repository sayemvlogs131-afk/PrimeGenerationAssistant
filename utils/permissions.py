from __future__ import annotations

import discord


def can_moderate(actor: discord.Member, target: discord.Member) -> tuple[bool, str]:
    if target == actor:
        return False, "You cannot moderate yourself."
    if target.id == actor.guild.owner_id:
        return False, "You cannot moderate the server owner."
    if actor.id == actor.guild.owner_id:
        return True, ""
    if target.top_role >= actor.top_role:
        return False, "You cannot moderate a member with an equal or higher role."
    return True, ""


def bot_can_moderate(guild: discord.Guild, target: discord.Member) -> tuple[bool, str]:
    me = guild.me
    if me is None:
        return False, "I could not resolve my bot member in this server."
    if target.id == guild.owner_id:
        return False, "I cannot moderate the server owner."
    if target.top_role >= me.top_role:
        return False, "I cannot moderate that member because their role is equal to or higher than mine."
    return True, ""


def bot_can_manage_role(guild: discord.Guild, role: discord.Role) -> tuple[bool, str]:
    me = guild.me
    if me is None:
        return False, "I could not resolve my bot member in this server."
    if role.is_default():
        return False, "The @everyone role cannot be assigned or removed."
    if role.managed:
        return False, "That role is managed by an integration and cannot be assigned manually."
    if role >= me.top_role:
        return False, "That role is higher than or equal to my top role."
    return True, ""


def has_hierarchy_permission(actor: discord.Member, role: discord.Role) -> tuple[bool, str]:
    if actor.id == actor.guild.owner_id:
        return True, ""
    if role >= actor.top_role:
        return False, "You cannot manage a role equal to or higher than your top role."
    return True, ""
