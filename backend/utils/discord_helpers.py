from __future__ import annotations

import discord
from fastapi import HTTPException


def get_text_channel(guild: discord.Guild, channel_id: int | None):
    if not channel_id:
        return None
    ch = guild.get_channel(int(channel_id))
    if isinstance(ch, (discord.TextChannel, discord.Thread)):
        return ch
    return None


def role_or_404(guild: discord.Guild, role_id: int) -> discord.Role:
    role = guild.get_role(int(role_id))
    if not role:
        raise HTTPException(status_code=404, detail="Role not found")
    return role


def can_manage_role(guild: discord.Guild, role: discord.Role) -> None:
    me = guild.me
    if not me:
        raise HTTPException(status_code=500, detail="Bot member unavailable")
    if role.managed:
        raise HTTPException(status_code=400, detail="That role is managed by an integration")
    if role >= me.top_role and me.id != guild.owner_id:
        raise HTTPException(status_code=403, detail="I cannot manage that role due to role hierarchy")
    if role.is_default():
        raise HTTPException(status_code=400, detail="Cannot modify @everyone")


def can_act_on_member(guild: discord.Guild, actor_is_owner: bool, target: discord.Member, action: str = "moderate") -> None:
    me = guild.me
    if not me:
        raise HTTPException(status_code=500, detail="Bot member unavailable")
    if target.id == guild.owner_id:
        raise HTTPException(status_code=403, detail=f"Cannot {action} the server owner")
    if me.id != guild.owner_id and target.top_role >= me.top_role:
        raise HTTPException(status_code=403, detail=f"I cannot {action} this member due to role hierarchy")
