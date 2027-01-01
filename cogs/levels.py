from __future__ import annotations

import logging
import math
import random
import time
from datetime import UTC, datetime

import discord
from discord import app_commands
from discord.ext import commands

from config import ALLOWED_GUILD_ID
from utils.checks import guild_only, is_admin
from utils.embeds import base_embed, error_embed, info_embed, success_embed
from utils.permissions import bot_can_manage_role, has_hierarchy_permission

log = logging.getLogger("prime-bot")


def level_for_xp(xp: int) -> int:
    # Simple curve: level = floor(sqrt(xp / 100))
    if xp <= 0:
        return 0
    return int(math.floor(math.sqrt(xp / 100)))


def xp_for_level(level: int) -> int:
    return (level ** 2) * 100


class Levels(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self._cooldowns: dict[tuple[int, int], float] = {}

    levels = app_commands.Group(name="levels", description="Leveling system configuration.")

    @app_commands.command(name="rank", description="View your or another member's rank.")
    @app_commands.describe(member="Member to view")
    @guild_only()
    @app_commands.checks.cooldown(3, 10.0, key=lambda i: (i.guild_id, i.user.id))
    async def rank(self, interaction: discord.Interaction, member: discord.Member | None = None):
        assert interaction.guild
        target = member or interaction.user
        if not isinstance(target, discord.Member):
            return await interaction.response.send_message(embed=error_embed("Server Only", "Use this in a server."), ephemeral=True)
        row = await self.bot.db.fetchone("SELECT xp, level FROM levels WHERE guild_id = ? AND user_id = ?", (interaction.guild.id, target.id))
        xp = int(row["xp"]) if row else 0
        level = int(row["level"]) if row else level_for_xp(xp)
        next_level = level + 1
        current_level_xp = xp_for_level(level)
        next_level_xp = xp_for_level(next_level)
        progress = xp - current_level_xp
        needed = max(1, next_level_xp - current_level_xp)
        pct = min(1.0, max(0.0, progress / needed))
        bar_len = 12
        filled = int(round(pct * bar_len))
        bar = "█" * filled + "░" * (bar_len - filled)

        # Rank position (count rows with more XP instead of loading everyone)
        above = await self.bot.db.fetchone(
            "SELECT COUNT(*) AS c FROM levels WHERE guild_id = ? AND xp > ?",
            (interaction.guild.id, xp),
        )
        rank_pos = int(above["c"] or 0) + 1 if above else 1

        embed = base_embed(f"Rank — {target.display_name}", f"{target.mention}'s level progress in **{interaction.guild.name}**")
        embed.set_thumbnail(url=target.display_avatar.url)
        embed.add_field(name="Level", value=str(level), inline=True)
        embed.add_field(name="XP", value=f"{xp} / {next_level_xp}", inline=True)
        embed.add_field(name="Rank", value=f"#{rank_pos}", inline=True)
        embed.add_field(name="Progress", value=f"`{bar}` {int(pct*100)}%", inline=False)
        await interaction.response.send_message(embed=embed)

    @app_commands.command(name="leaderboard", description="View the server XP leaderboard.")
    @guild_only()
    @app_commands.checks.cooldown(3, 10.0, key=lambda i: (i.guild_id, i.user.id))
    async def leaderboard(self, interaction: discord.Interaction):
        assert interaction.guild
        rows = await self.bot.db.fetchall("SELECT user_id, xp, level FROM levels WHERE guild_id = ? ORDER BY xp DESC LIMIT 10", (interaction.guild.id,))
        if not rows:
            return await interaction.response.send_message(embed=info_embed("Leaderboard", "No XP data yet. Start chatting to earn levels!"))
        lines = []
        for i, r in enumerate(rows, start=1):
            member = interaction.guild.get_member(int(r["user_id"]))
            name = member.display_name if member else f"User {r['user_id']}"
            medal = {1: "🥇", 2: "🥈", 3: "🥉"}.get(i, f"#{i}")
            lines.append(f"{medal} **{name}** — Level {r['level']} • {r['xp']} XP")
        embed = base_embed(f"🏆 {interaction.guild.name} Leaderboard", "\n".join(lines), hero=False)
        await interaction.response.send_message(embed=embed)

    @levels.command(name="setup", description="Configure the leveling system.")
    @app_commands.describe(enabled="Enable leveling", announce_channel="Channel for level-up messages (optional)", cooldown_seconds="XP cooldown in seconds", min_xp="Min XP per message", max_xp="Max XP per message")
    @guild_only()
    @is_admin()
    @app_commands.checks.cooldown(2, 10.0, key=lambda i: (i.guild_id, i.user.id))
    async def setup(self, interaction: discord.Interaction, enabled: bool, announce_channel: discord.TextChannel | None = None, cooldown_seconds: app_commands.Range[int, 10, 300] = 60, min_xp: app_commands.Range[int, 1, 100] = 15, max_xp: app_commands.Range[int, 1, 100] = 25):
        if min_xp > max_xp:
            return await interaction.response.send_message(embed=error_embed("Invalid Range", "min_xp cannot be greater than max_xp."), ephemeral=True)
        gid = interaction.guild_id
        assert gid
        await self.bot.db.set_guild_settings(
            gid,
            {
                "level_enabled": int(enabled),
                "level_announce_channel_id": announce_channel.id if announce_channel else None,
                "level_cooldown_seconds": int(cooldown_seconds),
                "level_min_xp": int(min_xp),
                "level_max_xp": int(max_xp),
            },
        )
        await interaction.response.send_message(embed=success_embed("Levels Configured", f"Leveling **{'enabled' if enabled else 'disabled'}**.\nCooldown: `{cooldown_seconds}s`\nXP range: `{min_xp}-{max_xp}`\nAnnounce: {announce_channel.mention if announce_channel else 'same channel / none'}"), ephemeral=True)

    @levels.command(name="disable", description="Disable leveling in this server.")
    @guild_only()
    @is_admin()
    @app_commands.checks.cooldown(3, 10.0, key=lambda i: (i.guild_id, i.user.id))
    async def disable(self, interaction: discord.Interaction):
        await self.bot.db.set_guild_setting(interaction.guild_id, "level_enabled", 0)
        await interaction.response.send_message(embed=success_embed("Levels Disabled", "Leveling has been disabled."), ephemeral=True)

    @levels.command(name="enable", description="Enable leveling in this server.")
    @guild_only()
    @is_admin()
    @app_commands.checks.cooldown(3, 10.0, key=lambda i: (i.guild_id, i.user.id))
    async def enable(self, interaction: discord.Interaction):
        await self.bot.db.set_guild_setting(interaction.guild_id, "level_enabled", 1)
        await interaction.response.send_message(embed=success_embed("Levels Enabled", "Leveling has been enabled."), ephemeral=True)

    @levels.command(name="set-announce-channel", description="Set the level-up announcement channel.")
    @app_commands.describe(channel="Channel for level-up announcements (leave empty to use current channel)")
    @guild_only()
    @is_admin()
    @app_commands.checks.cooldown(2, 15.0, key=lambda i: (i.guild_id, i.user.id))
    async def set_announce(self, interaction: discord.Interaction, channel: discord.TextChannel | None = None):
        await self.bot.db.set_guild_setting(interaction.guild_id, "level_announce_channel_id", channel.id if channel else None)
        await interaction.response.send_message(embed=success_embed("Announcement Channel Set", f"Level-up announcements will be sent to {channel.mention if channel else 'the message channel (when possible)'}."), ephemeral=True)

    @levels.command(name="add-reward", description="Add a role reward for reaching a level.")
    @app_commands.describe(level="Level required", role="Role to award")
    @guild_only()
    @is_admin()
    @app_commands.checks.cooldown(3, 10.0, key=lambda i: (i.guild_id, i.user.id))
    async def add_reward(self, interaction: discord.Interaction, level: app_commands.Range[int, 1, 500], role: discord.Role):
        assert interaction.guild and isinstance(interaction.user, discord.Member)
        ok, msg = has_hierarchy_permission(interaction.user, role)
        if not ok:
            return await interaction.response.send_message(embed=error_embed("Cannot Manage Role", msg), ephemeral=True)
        ok, msg = bot_can_manage_role(interaction.guild, role)
        if not ok:
            return await interaction.response.send_message(embed=error_embed("Cannot Manage Role", msg), ephemeral=True)
        await self.bot.db.execute("INSERT OR IGNORE INTO level_rewards (guild_id, level, role_id) VALUES (?, ?, ?)", (interaction.guild_id, level, role.id))
        await interaction.response.send_message(embed=success_embed("Reward Added", f"Members reaching level **{level}** will receive {role.mention}."), ephemeral=True)

    @levels.command(name="remove-reward", description="Remove a level reward.")
    @app_commands.describe(level="Level", role="Role to remove")
    @guild_only()
    @is_admin()
    @app_commands.checks.cooldown(2, 15.0, key=lambda i: (i.guild_id, i.user.id))
    async def remove_reward(self, interaction: discord.Interaction, level: app_commands.Range[int, 1, 500], role: discord.Role):
        await self.bot.db.execute("DELETE FROM level_rewards WHERE guild_id = ? AND level = ? AND role_id = ?", (interaction.guild_id, level, role.id))
        await interaction.response.send_message(embed=success_embed("Reward Removed", f"Removed {role.mention} from level **{level}** rewards."), ephemeral=True)

    @levels.command(name="rewards", description="List level role rewards.")
    @guild_only()
    @app_commands.checks.cooldown(3, 10.0, key=lambda i: (i.guild_id, i.user.id))
    async def rewards(self, interaction: discord.Interaction):
        rows = await self.bot.db.fetchall("SELECT level, role_id FROM level_rewards WHERE guild_id = ? ORDER BY level ASC", (interaction.guild_id,))
        if not rows:
            return await interaction.response.send_message(embed=info_embed("Level Rewards", "No level rewards configured."), ephemeral=True)
        lines = [f"• Level **{r['level']}** → <@&{r['role_id']}>" for r in rows]
        description = "\n".join(lines)
        if len(description) > 3900:
            description = description[:3899].rstrip() + "…"
        await interaction.response.send_message(embed=info_embed(f"Level Rewards ({len(rows)})", description, hero=False), ephemeral=True)

    @levels.command(name="disable-channel", description="Disable XP gain in a channel.")
    @app_commands.describe(channel="Channel to disable XP in")
    @guild_only()
    @is_admin()
    @app_commands.checks.cooldown(3, 10.0, key=lambda i: (i.guild_id, i.user.id))
    async def disable_channel(self, interaction: discord.Interaction, channel: discord.TextChannel):
        await self.bot.db.execute("INSERT OR IGNORE INTO level_disabled_channels (guild_id, channel_id) VALUES (?, ?)", (interaction.guild_id, channel.id))
        await interaction.response.send_message(embed=success_embed("Channel Disabled", f"XP gain disabled in {channel.mention}."), ephemeral=True)

    @levels.command(name="enable-channel", description="Re-enable XP gain in a channel.")
    @app_commands.describe(channel="Channel to enable XP in")
    @guild_only()
    @is_admin()
    @app_commands.checks.cooldown(3, 10.0, key=lambda i: (i.guild_id, i.user.id))
    async def enable_channel(self, interaction: discord.Interaction, channel: discord.TextChannel):
        await self.bot.db.execute("DELETE FROM level_disabled_channels WHERE guild_id = ? AND channel_id = ?", (interaction.guild_id, channel.id))
        await interaction.response.send_message(embed=success_embed("Channel Enabled", f"XP gain enabled in {channel.mention}."), ephemeral=True)

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message):
        if not message.guild or message.author.bot or message.webhook_id is not None:
            return
        if ALLOWED_GUILD_ID and message.guild.id != ALLOWED_GUILD_ID:
            return
        if not isinstance(message.author, discord.Member):
            return
        # ignore commands-like invocations
        if (message.content or "").startswith(("/", "!", "?")):
            return
        s = await self.bot.db.get_guild_settings(message.guild.id)
        if not s.get("level_enabled", 1):
            return
        # disabled channel?
        disabled = await self.bot.db.fetchone("SELECT 1 FROM level_disabled_channels WHERE guild_id = ? AND channel_id = ?", (message.guild.id, message.channel.id))
        if disabled:
            return
        # disabled role?
        disabled_roles = {
            int(r["role_id"])
            for r in await self.bot.db.fetchall(
                "SELECT role_id FROM level_disabled_roles WHERE guild_id = ?", (message.guild.id,)
            )
        }
        if disabled_roles and any(r.id in disabled_roles for r in message.author.roles):
            return
        # cooldown
        key = (message.guild.id, message.author.id)
        now = time.monotonic()
        cooldown = int(s.get("level_cooldown_seconds", 60))
        if now - self._cooldowns.get(key, 0) < cooldown:
            return
        self._cooldowns[key] = now

        min_xp = int(s.get("level_min_xp", 15))
        max_xp = int(s.get("level_max_xp", 25))
        if max_xp < min_xp:
            max_xp = min_xp
        gain = random.randint(min_xp, max_xp)

        try:
            row = await self.bot.db.fetchone("SELECT xp, level FROM levels WHERE guild_id = ? AND user_id = ?", (message.guild.id, message.author.id))
            old_xp = int(row["xp"]) if row else 0
            old_level = int(row["level"]) if row else level_for_xp(old_xp)
            new_xp = old_xp + gain
            new_level = level_for_xp(new_xp)
            await self.bot.db.execute(
                "INSERT INTO levels (guild_id, user_id, xp, level, last_xp_at) VALUES (?, ?, ?, ?, ?) "
                "ON CONFLICT(guild_id, user_id) DO UPDATE SET xp=excluded.xp, level=excluded.level, last_xp_at=excluded.last_xp_at",
                (message.guild.id, message.author.id, new_xp, new_level, datetime.now(UTC).isoformat())
            )
        except Exception:
            self._cooldowns.pop(key, None)
            log.warning("Failed to save XP for member %s in guild %s", message.author.id, message.guild.id, exc_info=True)
            return

        if new_level > old_level:
            # level up
            announce_channel_id = s.get("level_announce_channel_id")
            channel = message.guild.get_channel(int(announce_channel_id)) if announce_channel_id else message.channel
            if isinstance(channel, discord.TextChannel):
                embed = base_embed("🎉 Level Up!", f"Congratulations {message.author.mention}! You reached **Level {new_level}**.")
                embed.set_thumbnail(url=message.author.display_avatar.url)
                try:
                    await channel.send(embed=embed)
                except Exception:
                    pass
            # rewards
            reward_rows = await self.bot.db.fetchall("SELECT role_id FROM level_rewards WHERE guild_id = ? AND level <= ?", (message.guild.id, new_level))
            for rr in reward_rows:
                role = message.guild.get_role(int(rr["role_id"]))
                if role and role not in message.author.roles:
                    ok, _ = bot_can_manage_role(message.guild, role)
                    if ok:
                        try:
                            await message.author.add_roles(role, reason=f"Level reward (level {new_level})")
                        except Exception:
                            pass


async def setup(bot: commands.Bot):
    await bot.add_cog(Levels(bot))
