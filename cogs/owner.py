from __future__ import annotations

import os

import discord
from discord import app_commands
from discord.ext import commands

from config import ALLOWED_GUILD_ID, settings
from utils.checks import guild_only, is_admin, is_owner
from utils.embeds import error_embed, success_embed


class Owner(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    @app_commands.command(name="backup-db", description="Create a database backup (owner only).")
    @guild_only()
    @is_owner()
    @app_commands.checks.cooldown(2, 30.0, key=lambda i: (i.guild_id, i.user.id))
    async def backup_db(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True, thinking=True)
        try:
            path = await self.bot.db.backup(settings.backup_dir)
            size = os.path.getsize(path)
            await interaction.followup.send(embed=success_embed("Backup Created", f"Backup saved to `{path}` ({size} bytes)."), ephemeral=True)
        except Exception as e:
            await interaction.followup.send(embed=error_embed("Backup Failed", f"Could not create backup: {e}"), ephemeral=True)

    @app_commands.command(name="sync-commands", description="Re-sync slash commands (owner only). Fixes duplicates.")
    @is_owner()
    @app_commands.checks.cooldown(2, 15.0, key=lambda i: i.user.id)
    async def sync_commands(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True, thinking=True)
        try:
            app_id = self.bot.application_id or interaction.client.application_id
            guild_id = settings.test_guild_id or ALLOWED_GUILD_ID

            # 1) Clear GLOBAL commands on Discord (common cause of duplicates).
            if app_id:
                await self.bot.http.bulk_upsert_global_commands(app_id, [])

            # 2) Sync GUILD commands.
            guild_synced = []
            if guild_id:
                guild_obj = discord.Object(id=guild_id)
                # Ensure local tree has commands; copy_global_to is safe if tree contains globals.
                self.bot.tree.copy_global_to(guild=guild_obj)
                guild_synced = await self.bot.tree.sync(guild=guild_obj)

            await interaction.followup.send(
                embed=success_embed(
                    "Commands Synced",
                    f"Guild commands synced: **{len(guild_synced)}**\nGlobal commands cleared: **Yes**\n\nIf duplicates were showing before, they should be gone now (Discord may take a moment to refresh)."
                ),
                ephemeral=True,
            )
        except Exception as e:
            await interaction.followup.send(embed=error_embed("Sync Failed", str(e)), ephemeral=True)


async def setup(bot: commands.Bot):
    await bot.add_cog(Owner(bot))
