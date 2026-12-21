from __future__ import annotations

import discord
from discord import app_commands
from discord.ext import commands

from utils.checks import guild_only, is_admin
from utils.embeds import base_embed, error_embed, info_embed, success_embed
from utils.permissions import bot_can_manage_role, has_hierarchy_permission


class RoleButton(discord.ui.Button):
    def __init__(self, role_id: int, label: str, style: discord.ButtonStyle = discord.ButtonStyle.secondary, emoji: str | None = None, custom_id: str | None = None):
        super().__init__(label=label, style=style, emoji=emoji, custom_id=custom_id or f"pg:rr:{role_id}")
        self.role_id = role_id

    async def callback(self, interaction: discord.Interaction):
        if not interaction.guild or not isinstance(interaction.user, discord.Member):
            return await interaction.response.send_message(embed=error_embed("Server Only", "Use this in a server."), ephemeral=True)
        role = interaction.guild.get_role(self.role_id)
        if not role:
            return await interaction.response.send_message(embed=error_embed("Role Missing", "That role no longer exists. Please contact an admin."), ephemeral=True)
        me = interaction.guild.me
        if not me or role >= me.top_role:
            return await interaction.response.send_message(embed=error_embed("Role Too High", "I cannot manage that role due to role hierarchy."), ephemeral=True)
        try:
            if role in interaction.user.roles:
                await interaction.user.remove_roles(role, reason="Reaction role toggle")
                await interaction.response.send_message(embed=success_embed("Role Removed", f"Removed {role.mention}."), ephemeral=True)
            else:
                await interaction.user.add_roles(role, reason="Reaction role toggle")
                await interaction.response.send_message(embed=success_embed("Role Added", f"Added {role.mention}."), ephemeral=True)
        except discord.Forbidden:
            await interaction.response.send_message(embed=error_embed("Missing Permission", "I couldn't update your roles. Check my permissions/role position."), ephemeral=True)


class RoleSelect(discord.ui.Select):
    def __init__(self, guild_id: int, options_data: list[dict], custom_id: str, placeholder: str = "Select roles to toggle"):
        options = []
        for o in options_data[:25]:
            options.append(discord.SelectOption(label=o["label"][:100], value=str(o["role_id"]), description="Toggle this role"[:100]))
        # min_values 0 allows deselecting; max is number of options
        max_v = min(len(options), 25) if options else 1
        super().__init__(placeholder=placeholder, min_values=0, max_values=max_v, options=options, custom_id=custom_id)
        self.guild_id = guild_id

    async def callback(self, interaction: discord.Interaction):
        await handle_role_select(interaction, {int(v) for v in self.values})


async def handle_role_select(interaction: discord.Interaction, selected: set[int]):
    if not interaction.guild or not isinstance(interaction.user, discord.Member):
        return await interaction.response.send_message(embed=error_embed("Server Only", "Use this in a server."), ephemeral=True)
    added, removed, failed = [], [], []
    for role_id in selected:
        role = interaction.guild.get_role(role_id)
        if not role:
            failed.append(str(role_id))
            continue
        if interaction.guild.me and role >= interaction.guild.me.top_role:
            failed.append(role.name)
            continue
        try:
            if role in interaction.user.roles:
                await interaction.user.remove_roles(role, reason="Reaction role select toggle")
                removed.append(role.mention)
            else:
                await interaction.user.add_roles(role, reason="Reaction role select toggle")
                added.append(role.mention)
        except Exception:
            failed.append(getattr(role, "name", str(role_id)))
    parts = []
    if added:
        parts.append("**Added:** " + ", ".join(added))
    if removed:
        parts.append("**Removed:** " + ", ".join(removed))
    if failed:
        parts.append("**Failed:** " + ", ".join(failed))
    if not parts:
        parts.append("No changes made.")
    if interaction.response.is_done():
        await interaction.followup.send(embed=info_embed("Roles Updated", "\n".join(parts), hero=False), ephemeral=True)
    else:
        await interaction.response.send_message(embed=info_embed("Roles Updated", "\n".join(parts), hero=False), ephemeral=True)

class RolePanelView(discord.ui.View):
    def __init__(self, items: list[discord.ui.Item] | None = None):
        super().__init__(timeout=None)
        if items:
            for i in items:
                self.add_item(i)


class ReactionRoles(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self._loaded = False

    async def cog_load(self):
        self._loaded = True

    reactionrole = app_commands.Group(name="reactionrole", description="Create and manage role panels.")

    @reactionrole.command(name="create", description="Create a role panel message (buttons or select menu).")
    @app_commands.describe(channel="Channel to post panel in", title="Panel title", description="Panel description", mode="button or select")
    @app_commands.choices(mode=[
        app_commands.Choice(name="Buttons (one role per button, add via /reactionrole add)", value="buttons"),
        app_commands.Choice(name="Select Menu (add roles via /reactionrole add)", value="select"),
    ])
    @guild_only()
    @is_admin()
    @app_commands.checks.bot_has_permissions(send_messages=True, embed_links=True, manage_roles=True)
    @app_commands.checks.cooldown(2, 15.0, key=lambda i: (i.guild_id, i.user.id))
    async def create(self, interaction: discord.Interaction, channel: discord.TextChannel, title: str, description: str, mode: app_commands.Choice[str]):
        embed = base_embed(title, description)
        embed.set_footer(text="ᴘʀɪᴍᴇ ɢᴇɴᴇʀᴀᴛɪᴏɴ ᴀssɪsᴛᴀɴᴛ • Role Panel")
        if mode.value == "buttons":
            view = discord.ui.View(timeout=None)  # buttons added later
            msg = await channel.send(embed=embed, view=view)
        else:
            view = discord.ui.View(timeout=None)
            view.add_item(discord.ui.Button(label="Use /reactionrole add to configure", style=discord.ButtonStyle.secondary, disabled=True, custom_id=f"pg:rr:placeholder:{channel.id}"))
            msg = await channel.send(embed=embed, view=view)
        await self.bot.db.execute(
            "INSERT INTO reaction_roles (guild_id, channel_id, message_id, role_id, emoji, label, style, mode, custom_id) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (interaction.guild_id, channel.id, msg.id, 0, None, "__panel__", None, mode.value, f"panel:{msg.id}")
        )
        await interaction.response.send_message(embed=success_embed("Role Panel Created", f"Panel created in {channel.mention} (message ID `{msg.id}`).\nMode: **{mode.name}**\nAdd roles with `/reactionrole add`. "), ephemeral=True)

    @reactionrole.command(name="add", description="Add a role to an existing role panel.")
    @app_commands.describe(message_id="Panel message ID", role="Role to add", label="Button/menu label", emoji="Optional emoji")
    @guild_only()
    @is_admin()
    @app_commands.checks.cooldown(3, 10.0, key=lambda i: (i.guild_id, i.user.id))
    async def add(self, interaction: discord.Interaction, message_id: str, role: discord.Role, label: str, emoji: str | None = None):
        assert interaction.guild and isinstance(interaction.user, discord.Member)
        try:
            mid = int(message_id)
        except ValueError:
            return await interaction.response.send_message(embed=error_embed("Invalid ID", "Message ID must be a number."), ephemeral=True)
        ok, msg = has_hierarchy_permission(interaction.user, role)
        if not ok:
            return await interaction.response.send_message(embed=error_embed("Cannot Manage Role", msg), ephemeral=True)
        ok, msg = bot_can_manage_role(interaction.guild, role)
        if not ok:
            return await interaction.response.send_message(embed=error_embed("Cannot Use Role", msg), ephemeral=True)

        panel_rows = await self.bot.db.fetchall("SELECT * FROM reaction_roles WHERE guild_id = ? AND message_id = ? ORDER BY id ASC", (interaction.guild_id, mid))
        if not panel_rows:
            return await interaction.response.send_message(embed=error_embed("Panel Not Found", "No role panel found with that message ID in this server."), ephemeral=True)
        mode = panel_rows[0]["mode"]
        custom_id = f"pg:rr:{mid}:{role.id}"
        await self.bot.db.execute(
            "INSERT INTO reaction_roles (guild_id, channel_id, message_id, role_id, emoji, label, style, mode, custom_id) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (interaction.guild_id, panel_rows[0]["channel_id"], mid, role.id, emoji, label, "secondary", mode, custom_id)
        )
        await self._refresh_panel(interaction.guild, mid)
        await interaction.response.send_message(embed=success_embed("Role Added", f"Added {role.mention} to panel `{mid}`."), ephemeral=True)

    async def _refresh_panel(self, guild: discord.Guild, message_id: int):
        rows = await self.bot.db.fetchall("SELECT * FROM reaction_roles WHERE guild_id = ? AND message_id = ? AND role_id != 0 ORDER BY id ASC", (guild.id, message_id))
        panel = await self.bot.db.fetchone("SELECT * FROM reaction_roles WHERE guild_id = ? AND message_id = ? AND role_id = 0 LIMIT 1", (guild.id, message_id))
        if not panel:
            return
        channel = guild.get_channel(int(panel["channel_id"]))
        if not isinstance(channel, discord.TextChannel):
            return
        try:
            msg = await channel.fetch_message(message_id)
        except Exception:
            return
        mode = panel["mode"]
        view = discord.ui.View(timeout=None)
        if mode == "buttons":
            for r in rows[:25]:
                cid = r["custom_id"] or f"pg:rr:{message_id}:{r['role_id']}"
                view.add_item(RoleButton(role_id=int(r["role_id"]), label=r["label"] or "Role", emoji=r["emoji"], custom_id=cid))
        else:
            if rows:
                data = [{"label": r["label"] or f"Role {r['role_id']}", "role_id": r["role_id"]} for r in rows[:25]]
                view.add_item(RoleSelect(guild.id, data, custom_id=f"pg:rr:select:{message_id}", placeholder="Choose roles to toggle"))
            else:
                view.add_item(discord.ui.Button(label="No roles configured yet", style=discord.ButtonStyle.secondary, disabled=True, custom_id=f"pg:rr:empty:{message_id}"))
        try:
            await msg.edit(view=view)
        except Exception:
            pass

    @reactionrole.command(name="remove", description="Remove a role from a role panel.")
    @app_commands.describe(message_id="Panel message ID", role="Role to remove")
    @guild_only()
    @is_admin()
    @app_commands.checks.cooldown(2, 15.0, key=lambda i: (i.guild_id, i.user.id))
    async def remove(self, interaction: discord.Interaction, message_id: str, role: discord.Role):
        try:
            mid = int(message_id)
        except ValueError:
            return await interaction.response.send_message(embed=error_embed("Invalid ID", "Message ID must be a number."), ephemeral=True)
        await self.bot.db.execute("DELETE FROM reaction_roles WHERE guild_id = ? AND message_id = ? AND role_id = ?", (interaction.guild_id, mid, role.id))
        assert interaction.guild
        await self._refresh_panel(interaction.guild, mid)
        await interaction.response.send_message(embed=success_embed("Role Removed", f"Removed {role.mention} from panel `{mid}`."), ephemeral=True)

    @reactionrole.command(name="delete", description="Delete a role panel record (does not delete the message).")
    @app_commands.describe(message_id="Panel message ID")
    @guild_only()
    @is_admin()
    @app_commands.checks.cooldown(2, 15.0, key=lambda i: (i.guild_id, i.user.id))
    async def delete(self, interaction: discord.Interaction, message_id: str):
        try:
            mid = int(message_id)
        except ValueError:
            return await interaction.response.send_message(embed=error_embed("Invalid ID", "Message ID must be a number."), ephemeral=True)
        await self.bot.db.execute("DELETE FROM reaction_roles WHERE guild_id = ? AND message_id = ?", (interaction.guild_id, mid))
        await interaction.response.send_message(embed=success_embed("Panel Deleted", f"Panel `{mid}` configuration removed. You can delete the message manually."), ephemeral=True)

    @reactionrole.command(name="list", description="List role panels in this server.")
    @guild_only()
    @is_admin()
    @app_commands.checks.cooldown(3, 10.0, key=lambda i: (i.guild_id, i.user.id))
    async def list_panels(self, interaction: discord.Interaction):
        rows = await self.bot.db.fetchall(
            "SELECT message_id, channel_id, mode, COUNT(CASE WHEN role_id != 0 THEN 1 END) as role_count FROM reaction_roles WHERE guild_id = ? GROUP BY message_id, channel_id, mode ORDER BY message_id DESC",
            (interaction.guild_id,)
        )
        if not rows:
            return await interaction.response.send_message(embed=info_embed("Role Panels", "No role panels configured."), ephemeral=True)
        lines = []
        for r in rows:
            lines.append(f"• Message `{r['message_id']}` in <#{r['channel_id']}> — mode `{r['mode']}` — {r['role_count']} role(s)")
        await interaction.response.send_message(embed=info_embed("Role Panels", "\n".join(lines)[:3900], hero=False), ephemeral=True)

    @commands.Cog.listener()
    async def on_ready(self):
        # Rebuild views for known panels (best effort) so components render consistently after restart.
        if not self._loaded:
            return
        try:
            rows = await self.bot.db.fetchall("SELECT DISTINCT guild_id, message_id FROM reaction_roles WHERE role_id = 0")
            for r in rows:
                guild = self.bot.get_guild(int(r["guild_id"]))
                if guild:
                    await self._refresh_panel(guild, int(r["message_id"]))
        except Exception:
            pass


async def setup(bot: commands.Bot):
    await bot.add_cog(ReactionRoles(bot))
