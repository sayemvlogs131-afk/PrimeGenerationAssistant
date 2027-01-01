from __future__ import annotations

from datetime import UTC, datetime

import discord
from discord import app_commands
from discord.ext import commands

from config import ALLOWED_GUILD_ID
from utils.checks import guild_only, is_admin
from utils.embeds import error_embed, info_embed, success_embed
from utils.permissions import bot_can_manage_role, has_hierarchy_permission


class Autoroles(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    autorole = app_commands.Group(name="autorole", description="Configure automatic roles for new members.")

    @autorole.command(name="setup", description="Quick setup: enable autoroles and add a role.")
    @app_commands.describe(role="Role to assign on join", mode="Who should receive it")
    @app_commands.choices(mode=[
        app_commands.Choice(name="Everyone", value="all"),
        app_commands.Choice(name="Humans only", value="humans"),
        app_commands.Choice(name="Bots only", value="bots"),
    ])
    @guild_only()
    @is_admin()
    @app_commands.checks.bot_has_permissions(manage_roles=True)
    @app_commands.checks.cooldown(2, 10.0, key=lambda i: (i.guild_id, i.user.id))
    async def setup(self, interaction: discord.Interaction, role: discord.Role, mode: app_commands.Choice[str] | None = None):
        await self._add_autorole(interaction, role, mode)

    @autorole.command(name="add", description="Add a role to be assigned automatically on join.")
    @app_commands.describe(role="Role to assign", mode="Who should receive it")
    @app_commands.choices(mode=[
        app_commands.Choice(name="Everyone", value="all"),
        app_commands.Choice(name="Humans only", value="humans"),
        app_commands.Choice(name="Bots only", value="bots"),
    ])
    @guild_only()
    @is_admin()
    @app_commands.checks.bot_has_permissions(manage_roles=True)
    @app_commands.checks.cooldown(2, 10.0, key=lambda i: (i.guild_id, i.user.id))
    async def add(self, interaction: discord.Interaction, role: discord.Role, mode: app_commands.Choice[str] | None = None):
        await self._add_autorole(interaction, role, mode)

    async def _add_autorole(self, interaction: discord.Interaction, role: discord.Role, mode: app_commands.Choice[str] | None = None):
        assert interaction.guild and isinstance(interaction.user, discord.Member)
        ok, msg = has_hierarchy_permission(interaction.user, role)
        if not ok:
            return await interaction.response.send_message(embed=error_embed("Cannot Manage Role", msg), ephemeral=True)
        ok, msg = bot_can_manage_role(interaction.guild, role)
        if not ok:
            return await interaction.response.send_message(embed=error_embed("Cannot Assign Role", msg), ephemeral=True)
        mode_val = mode.value if mode else "all"
        bot_only = 1 if mode_val == "bots" else 0
        user_only = 1 if mode_val == "humans" else 0
        now = datetime.now(UTC).isoformat()
        gid = interaction.guild_id
        async with self.bot.db.transaction() as tx:
            # Replace any existing configuration for this role (the table PK
            # includes bot_only/user_only, so the same role could otherwise be
            # stored multiple times with different modes).
            await tx.execute("DELETE FROM autoroles WHERE guild_id = ? AND role_id = ?", (gid, role.id))
            await tx.execute(
                "INSERT INTO autoroles (guild_id, role_id, bot_only, user_only) VALUES (?, ?, ?, ?)",
                (gid, role.id, bot_only, user_only),
            )
            await tx.execute(
                "INSERT INTO guild_settings (guild_id, created_at, updated_at, autorole_enabled) VALUES (?, ?, ?, 1) "
                "ON CONFLICT(guild_id) DO UPDATE SET autorole_enabled = 1, updated_at = excluded.updated_at",
                (gid, now, now),
            )
        await interaction.response.send_message(embed=success_embed("Autorole Added", f"{role.mention} will be assigned automatically ({mode_val}).\nAutorole system is **enabled**."), ephemeral=True)

    @autorole.command(name="remove", description="Remove an autorole.")
    @app_commands.describe(role="Role to remove from autoroles")
    @guild_only()
    @is_admin()
    @app_commands.checks.cooldown(2, 15.0, key=lambda i: (i.guild_id, i.user.id))
    async def remove(self, interaction: discord.Interaction, role: discord.Role):
        await self.bot.db.execute("DELETE FROM autoroles WHERE guild_id = ? AND role_id = ?", (interaction.guild_id, role.id))
        await interaction.response.send_message(embed=success_embed("Autorole Removed", f"{role.mention} removed from autoroles."), ephemeral=True)

    @autorole.command(name="view", description="View configured autoroles.")
    @guild_only()
    @is_admin()
    @app_commands.checks.cooldown(3, 10.0, key=lambda i: (i.guild_id, i.user.id))
    async def view(self, interaction: discord.Interaction):
        rows = await self.bot.db.fetchall("SELECT role_id, bot_only, user_only FROM autoroles WHERE guild_id = ?", (interaction.guild_id,))
        s = await self.bot.db.get_guild_settings(interaction.guild_id)
        status = "Enabled" if s.get("autorole_enabled") else "Disabled"
        if not rows:
            return await interaction.response.send_message(embed=info_embed("Autoroles", f"Status: **{status}**\n\nNo autoroles configured."), ephemeral=True)
        lines = [f"Status: **{status}**\n"]
        for r in rows[:50]:
            mode = "bots only" if r["bot_only"] else ("humans only" if r["user_only"] else "everyone")
            lines.append(f"• <@&{r['role_id']}> — `{mode}`")
        description = "\n".join(lines)
        if len(rows) > 50:
            description += f"\n…and {len(rows) - 50} more."
        if len(description) > 4096:
            description = description[:4093].rstrip() + "…"
        await interaction.response.send_message(embed=info_embed(f"Configured Autoroles ({len(rows)})", description), ephemeral=True)

    @autorole.command(name="disable", description="Disable all autoroles (keeps config).")
    @guild_only()
    @is_admin()
    @app_commands.checks.cooldown(3, 10.0, key=lambda i: (i.guild_id, i.user.id))
    async def disable(self, interaction: discord.Interaction):
        await self.bot.db.set_guild_setting(interaction.guild_id, "autorole_enabled", 0)
        await interaction.response.send_message(embed=success_embed("Autoroles Disabled", "Autoroles have been disabled. Use `/autorole enable` or `/autorole setup` to re-enable."), ephemeral=True)

    @autorole.command(name="enable", description="Enable autoroles.")
    @guild_only()
    @is_admin()
    @app_commands.checks.cooldown(3, 10.0, key=lambda i: (i.guild_id, i.user.id))
    async def enable(self, interaction: discord.Interaction):
        await self.bot.db.set_guild_setting(interaction.guild_id, "autorole_enabled", 1)
        await interaction.response.send_message(embed=success_embed("Autoroles Enabled", "Autoroles are now enabled."), ephemeral=True)

    @autorole.command(name="clear", description="Remove all autorole configurations.")
    @guild_only()
    @is_admin()
    @app_commands.checks.cooldown(2, 15.0, key=lambda i: (i.guild_id, i.user.id))
    async def clear(self, interaction: discord.Interaction):
        await self.bot.db.execute("DELETE FROM autoroles WHERE guild_id = ?", (interaction.guild_id,))
        await self.bot.db.set_guild_setting(interaction.guild_id, "autorole_enabled", 0)
        await interaction.response.send_message(embed=success_embed("Autoroles Cleared", "All autorole configurations were removed."), ephemeral=True)

    @commands.Cog.listener()
    async def on_member_join(self, member: discord.Member):
        if ALLOWED_GUILD_ID and member.guild.id != ALLOWED_GUILD_ID:
            return
        s = await self.bot.db.get_guild_settings(member.guild.id)
        if not s.get("autorole_enabled"):
            return
        rows = await self.bot.db.fetchall("SELECT role_id, bot_only, user_only FROM autoroles WHERE guild_id = ?", (member.guild.id,))
        for r in rows:
            if r["bot_only"] and not member.bot:
                continue
            if r["user_only"] and member.bot:
                continue
            role = member.guild.get_role(int(r["role_id"]))
            if not role:
                continue
            ok, _ = bot_can_manage_role(member.guild, role)
            if not ok:
                continue
            try:
                await member.add_roles(role, reason="Prime Generation Assistant autorole")
            except Exception:
                pass


async def setup(bot: commands.Bot):
    await bot.add_cog(Autoroles(bot))
