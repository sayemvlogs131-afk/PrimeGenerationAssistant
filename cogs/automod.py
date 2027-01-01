from __future__ import annotations

import logging
import re
import time
from collections import defaultdict, deque
from datetime import timedelta

import discord
from discord import app_commands
from discord.ext import commands

from config import ALLOWED_GUILD_ID
from utils.checks import guild_only, is_admin
from utils.embeds import error_embed, info_embed, success_embed, warning_embed
from utils.logging_utils import send_log

log = logging.getLogger("prime-bot")

INVITE_RE = re.compile(r"(discord\.gg/|discord\.com/invite/|discordapp\.com/invite/)", re.IGNORECASE)
URL_RE = re.compile(r"https?://\S+", re.IGNORECASE)


class Automod(commands.Cog):
    """Automod and anti-raid system."""

    CACHE_TTL = 15.0

    def __init__(self, bot: commands.Bot):
        self.bot = bot
        # in-memory trackers: (guild_id, user_id) -> deque of timestamps
        self.msg_history: dict[tuple[int, int], deque[float]] = defaultdict(lambda: deque(maxlen=20))
        self.duplicate_history: dict[tuple[int, int], deque[str]] = defaultdict(lambda: deque(maxlen=10))
        # join tracking for raid detection
        self.join_history: dict[int, deque[float]] = defaultdict(lambda: deque(maxlen=50))
        # simple per-user cooldown to avoid double action
        self.action_cooldown: dict[tuple[int, int], float] = {}
        # guild_id -> (cached_at_monotonic, config dict)
        self._config_cache: dict[int, tuple[float, dict]] = {}

    def _invalidate_cache(self, guild_id: int | None) -> None:
        if guild_id is not None:
            self._config_cache.pop(guild_id, None)

    async def _get_config(self, guild_id: int) -> dict:
        now = time.monotonic()
        cached = self._config_cache.get(guild_id)
        if cached and now - cached[0] < self.CACHE_TTL:
            return cached[1]
        settings = await self.bot.db.get_guild_settings(guild_id)
        wl_channels = {
            int(r["channel_id"])
            for r in await self.bot.db.fetchall(
                "SELECT channel_id FROM automod_whitelist_channels WHERE guild_id = ?", (guild_id,)
            )
        }
        wl_roles = {
            int(r["role_id"])
            for r in await self.bot.db.fetchall(
                "SELECT role_id FROM automod_whitelist_roles WHERE guild_id = ?", (guild_id,)
            )
        }
        word_rows = await self.bot.db.fetchall(
            "SELECT word FROM automod_words WHERE guild_id = ?", (guild_id,)
        )
        words: list[re.Pattern[str]] = []
        for r in word_rows:
            w = str(r["word"] or "").strip().lower()
            if not w:
                continue
            try:
                words.append(re.compile(r"(?i)(?:^|[\s\W])" + re.escape(w) + r"(?:$|[\s\W])"))
            except re.error:
                continue
        config = {
            "settings": settings,
            "wl_channels": wl_channels,
            "wl_roles": wl_roles,
            "words": words,
        }
        self._config_cache[guild_id] = (now, config)
        return config

    # ---------- config group ----------
    automod = app_commands.Group(name="automod", description="Configure automod and anti-raid protection.")

    @automod.command(name="status", description="View automod status and settings.")
    @guild_only()
    @is_admin()
    @app_commands.checks.cooldown(3, 10.0, key=lambda i: (i.guild_id, i.user.id))
    async def status(self, interaction: discord.Interaction):
        s = await self.bot.db.get_guild_settings(interaction.guild_id)  # type: ignore
        def on(v): return "Enabled" if v else "Disabled"
        words = await self.bot.db.fetchall("SELECT word FROM automod_words WHERE guild_id = ? ORDER BY word LIMIT 20", (interaction.guild_id,))
        word_list = ", ".join(f"`{r['word']}`" for r in words) if words else "`None`"
        embed = info_embed("Automod Status", "Current automod configuration for this server.")
        embed.add_field(name="Master", value=on(s.get("automod_enabled")), inline=True)
        embed.add_field(name="Raid Protection", value=on(s.get("raid_protection_enabled")), inline=True)
        embed.add_field(name="Action", value=f"`{s.get('automod_action','warn')}`", inline=True)
        embed.add_field(name="Filters", value=(
            f"Spam: **{on(s.get('automod_spam_enabled'))}** ({s.get('automod_spam_messages',5)} msgs/{s.get('automod_spam_seconds',7)}s)\n"
            f"Mentions: **{on(s.get('automod_mentions_enabled'))}** (limit {s.get('automod_mention_limit',5)})\n"
            f"Invites: **{on(s.get('automod_invites_enabled'))}**\n"
            f"Links: **{on(s.get('automod_links_enabled'))}**\n"
            f"Bad words: **{on(s.get('automod_badwords_enabled'))}**\n"
            f"Caps: **{on(s.get('automod_caps_enabled'))}**\n"
            f"Duplicates: **{on(s.get('automod_duplicate_enabled'))}** ({s.get('automod_duplicate_messages',3)} repeats)"
        ), inline=False)
        embed.add_field(name="Banned Words (sample)", value=word_list[:1000], inline=False)
        await interaction.response.send_message(embed=embed, ephemeral=True)

    @automod.command(name="toggle", description="Enable or disable automod master switch.")
    @app_commands.describe(enabled="Enable automod?")
    @guild_only()
    @is_admin()
    @app_commands.checks.cooldown(3, 10.0, key=lambda i: (i.guild_id, i.user.id))
    async def toggle(self, interaction: discord.Interaction, enabled: bool):
        await self.bot.db.set_guild_setting(interaction.guild_id, "automod_enabled", int(enabled))
        self._invalidate_cache(interaction.guild_id)
        await interaction.response.send_message(embed=success_embed("Automod Updated", f"Automod is now **{'enabled' if enabled else 'disabled'}**."), ephemeral=True)

    @automod.command(name="raid-protection", description="Enable or disable raid protection mode.")
    @app_commands.describe(enabled="Enable raid protection?")
    @guild_only()
    @is_admin()
    @app_commands.checks.cooldown(3, 10.0, key=lambda i: (i.guild_id, i.user.id))
    async def raid_protection(self, interaction: discord.Interaction, enabled: bool):
        await self.bot.db.set_guild_setting(interaction.guild_id, "raid_protection_enabled", int(enabled))
        self._invalidate_cache(interaction.guild_id)
        await interaction.response.send_message(embed=success_embed("Raid Protection Updated", f"Raid protection is now **{'enabled' if enabled else 'disabled'}**."), ephemeral=True)

    @automod.command(name="set-action", description="Set action when automod triggers (warn/timeout).")
    @app_commands.describe(action="Action to take")
    @app_commands.choices(action=[
        app_commands.Choice(name="Warn (log only)", value="warn"),
        app_commands.Choice(name="Timeout 5 minutes", value="timeout"),
        app_commands.Choice(name="Delete only", value="delete"),
    ])
    @guild_only()
    @is_admin()
    @app_commands.checks.cooldown(2, 10.0, key=lambda i: (i.guild_id, i.user.id))
    async def set_action(self, interaction: discord.Interaction, action: app_commands.Choice[str]):
        await self.bot.db.set_guild_setting(interaction.guild_id, "automod_action", action.value)
        self._invalidate_cache(interaction.guild_id)
        await interaction.response.send_message(embed=success_embed("Automod Action Set", f"Automod action set to **{action.name}**."), ephemeral=True)

    @automod.command(name="set-filter", description="Enable or disable a specific filter.")
    @app_commands.describe(filter_name="Filter to configure", enabled="Enable or disable")
    @app_commands.choices(filter_name=[
        app_commands.Choice(name="Spam / Flood", value="automod_spam_enabled"),
        app_commands.Choice(name="Mention Spam", value="automod_mentions_enabled"),
        app_commands.Choice(name="Discord Invites", value="automod_invites_enabled"),
        app_commands.Choice(name="Links", value="automod_links_enabled"),
        app_commands.Choice(name="Bad Words", value="automod_badwords_enabled"),
        app_commands.Choice(name="Excessive Caps", value="automod_caps_enabled"),
        app_commands.Choice(name="Duplicate Messages", value="automod_duplicate_enabled"),
    ])
    @guild_only()
    @is_admin()
    @app_commands.checks.cooldown(2, 10.0, key=lambda i: (i.guild_id, i.user.id))
    async def set_filter(self, interaction: discord.Interaction, filter_name: app_commands.Choice[str], enabled: bool):
        await self.bot.db.set_guild_setting(interaction.guild_id, filter_name.value, int(enabled))
        self._invalidate_cache(interaction.guild_id)
        await interaction.response.send_message(embed=success_embed("Filter Updated", f"**{filter_name.name}** is now **{'enabled' if enabled else 'disabled'}**."), ephemeral=True)

    @automod.command(name="set-limits", description="Configure automod thresholds.")
    @app_commands.describe(mention_limit="Max mentions per message", spam_messages="Messages per window", spam_seconds="Window seconds", duplicate_messages="Duplicate repeats")
    @guild_only()
    @is_admin()
    @app_commands.checks.cooldown(3, 10.0, key=lambda i: (i.guild_id, i.user.id))
    async def set_limits(self, interaction: discord.Interaction, mention_limit: app_commands.Range[int, 2, 20] | None = None,
                         spam_messages: app_commands.Range[int, 3, 20] | None = None, spam_seconds: app_commands.Range[int, 3, 30] | None = None,
                         duplicate_messages: app_commands.Range[int, 2, 10] | None = None):
        updates: dict[str, int] = {}
        if mention_limit is not None:
            updates["automod_mention_limit"] = mention_limit
        if spam_messages is not None:
            updates["automod_spam_messages"] = spam_messages
        if spam_seconds is not None:
            updates["automod_spam_seconds"] = spam_seconds
        if duplicate_messages is not None:
            updates["automod_duplicate_messages"] = duplicate_messages
        if updates:
            await self.bot.db.set_guild_settings(interaction.guild_id, updates)
        self._invalidate_cache(interaction.guild_id)
        await interaction.response.send_message(embed=success_embed("Limits Updated", "Automod limits have been updated."), ephemeral=True)

    @automod.command(name="add-word", description="Add a word to the banned-words filter.")
    @app_commands.describe(word="Word to ban (no spaces)")
    @guild_only()
    @is_admin()
    @app_commands.checks.cooldown(3, 10.0, key=lambda i: (i.guild_id, i.user.id))
    async def add_word(self, interaction: discord.Interaction, word: str):
        w = word.strip().lower()
        if not w or len(w) > 64:
            return await interaction.response.send_message(embed=error_embed("Invalid Word", "Provide a word between 1 and 64 characters."), ephemeral=True)
        if any(ch.isspace() for ch in w):
            return await interaction.response.send_message(embed=error_embed("Invalid Word", "Words cannot contain spaces."), ephemeral=True)
        await self.bot.db.execute("INSERT OR IGNORE INTO automod_words (guild_id, word) VALUES (?, ?)", (interaction.guild_id, w))
        self._invalidate_cache(interaction.guild_id)
        await interaction.response.send_message(embed=success_embed("Word Added", f"Added `{w}` to the banned words list."), ephemeral=True)

    @automod.command(name="remove-word", description="Remove a word from the banned-words filter.")
    @app_commands.describe(word="Word to remove")
    @guild_only()
    @is_admin()
    @app_commands.checks.cooldown(2, 15.0, key=lambda i: (i.guild_id, i.user.id))
    async def remove_word(self, interaction: discord.Interaction, word: str):
        w = word.strip().lower()
        await self.bot.db.execute("DELETE FROM automod_words WHERE guild_id = ? AND word = ?", (interaction.guild_id, w))
        self._invalidate_cache(interaction.guild_id)
        await interaction.response.send_message(embed=success_embed("Word Removed", f"Removed `{w}` from the banned words list (if it existed)."), ephemeral=True)

    @automod.command(name="list-words", description="List banned words.")
    @guild_only()
    @is_admin()
    @app_commands.checks.cooldown(3, 10.0, key=lambda i: (i.guild_id, i.user.id))
    async def list_words(self, interaction: discord.Interaction):
        rows = await self.bot.db.fetchall("SELECT word FROM automod_words WHERE guild_id = ? ORDER BY word", (interaction.guild_id,))
        if not rows:
            return await interaction.response.send_message(embed=info_embed("Banned Words", "No banned words configured."), ephemeral=True)
        words = [r["word"] for r in rows]
        chunks: list[str] = []
        current = ""
        for w in words:
            piece = f"`{w}` "
            if len(current) + len(piece) > 1800:
                chunks.append(current)
                current = piece
            else:
                current += piece
        if current:
            chunks.append(current)
        max_messages = 10
        shown = chunks[:max_messages]
        if len(chunks) > max_messages:
            shown[-1] += f"\n…and more (showing the first {max_messages} page(s) of {len(chunks)})."
        await interaction.response.send_message(embed=info_embed(f"Banned Words ({len(words)})", shown[0]), ephemeral=True)
        for chunk in shown[1:]:
            await interaction.followup.send(embed=info_embed("Banned Words (continued)", chunk), ephemeral=True)

    @automod.command(name="whitelist-role", description="Exempt a role from automod.")
    @app_commands.describe(role="Role to whitelist")
    @guild_only()
    @is_admin()
    @app_commands.checks.cooldown(2, 10.0, key=lambda i: (i.guild_id, i.user.id))
    async def whitelist_role(self, interaction: discord.Interaction, role: discord.Role):
        await self.bot.db.execute("INSERT OR IGNORE INTO automod_whitelist_roles (guild_id, role_id) VALUES (?, ?)", (interaction.guild_id, role.id))
        self._invalidate_cache(interaction.guild_id)
        await interaction.response.send_message(embed=success_embed("Role Whitelisted", f"{role.mention} is now exempt from automod."), ephemeral=True)

    @automod.command(name="unwhitelist-role", description="Remove a role from automod whitelist.")
    @app_commands.describe(role="Role to remove")
    @guild_only()
    @is_admin()
    @app_commands.checks.cooldown(2, 10.0, key=lambda i: (i.guild_id, i.user.id))
    async def unwhitelist_role(self, interaction: discord.Interaction, role: discord.Role):
        await self.bot.db.execute("DELETE FROM automod_whitelist_roles WHERE guild_id = ? AND role_id = ?", (interaction.guild_id, role.id))
        self._invalidate_cache(interaction.guild_id)
        await interaction.response.send_message(embed=success_embed("Role Removed", f"{role.mention} is no longer exempt from automod."), ephemeral=True)

    @automod.command(name="whitelist-channel", description="Exempt a channel from automod.")
    @app_commands.describe(channel="Channel to whitelist")
    @guild_only()
    @is_admin()
    @app_commands.checks.cooldown(3, 10.0, key=lambda i: (i.guild_id, i.user.id))
    async def whitelist_channel(self, interaction: discord.Interaction, channel: discord.TextChannel):
        await self.bot.db.execute("INSERT OR IGNORE INTO automod_whitelist_channels (guild_id, channel_id) VALUES (?, ?)", (interaction.guild_id, channel.id))
        self._invalidate_cache(interaction.guild_id)
        await interaction.response.send_message(embed=success_embed("Channel Whitelisted", f"{channel.mention} is now exempt from automod."), ephemeral=True)

    @automod.command(name="unwhitelist-channel", description="Remove a channel from automod whitelist.")
    @app_commands.describe(channel="Channel to remove")
    @guild_only()
    @is_admin()
    @app_commands.checks.cooldown(3, 10.0, key=lambda i: (i.guild_id, i.user.id))
    async def unwhitelist_channel(self, interaction: discord.Interaction, channel: discord.TextChannel):
        await self.bot.db.execute("DELETE FROM automod_whitelist_channels WHERE guild_id = ? AND channel_id = ?", (interaction.guild_id, channel.id))
        self._invalidate_cache(interaction.guild_id)
        await interaction.response.send_message(embed=success_embed("Channel Removed", f"{channel.mention} is no longer exempt from automod."), ephemeral=True)

    # ---------- enforcement ----------
    def _is_exempt(self, member: discord.Member, settings: dict, whitelisted_roles: set[int]) -> bool:
        p = member.guild_permissions
        if p.administrator or p.manage_guild or p.manage_messages:
            return True
        return any(r.id in whitelisted_roles for r in member.roles)

    async def _take_action(self, message: discord.Message, reason: str, settings: dict):
        guild = message.guild
        if not guild or not isinstance(message.author, discord.Member):
            return
        action = str(settings.get("automod_action", "warn") or "warn")
        # avoid spamming actions
        key = (guild.id, message.author.id)
        now = time.monotonic()
        recent = now - self.action_cooldown.get(key, 0.0) < 5
        self.action_cooldown[key] = now
        if recent:
            if action == "timeout":
                action = "delete"
            elif action == "warn":
                action = "log"

        deleted = False
        if action in ("delete", "timeout"):
            try:
                await message.delete()
                deleted = True
            except Exception:
                pass

        log_embed = warning_embed("Automod Action", f"**User:** {message.author.mention} (`{message.author.id}`)\n**Channel:** {message.channel.mention}\n**Reason:** {reason}\n**Action:** {action}")
        log_embed.add_field(name="Message Content", value=((message.content or "")[:1000] or "[no text content]"), inline=False)
        await send_log(self.bot, guild, "mod", log_embed)

        bot_id = self.bot.user.id if self.bot.user else 0
        if action == "timeout":
            try:
                until = discord.utils.utcnow() + timedelta(minutes=5)
                await message.author.timeout(until, reason=f"Automod: {reason}")
            except Exception:
                log.warning("Automod timeout failed for %s in guild %s", message.author.id, guild.id, exc_info=True)
            try:
                await self.bot.db.add_mod_case(
                    guild.id,
                    message.author.id,
                    bot_id,
                    "timeout",
                    f"Automod: {reason}",
                    {"source": "automod", "duration": "5m"},
                )
            except Exception:
                log.warning("Could not record automod timeout case in guild %s", guild.id, exc_info=True)
        elif action == "warn":
            try:
                await self.bot.db.add_warning(guild.id, message.author.id, bot_id, f"Automod: {reason}")
            except Exception:
                log.warning("Could not record automod warning in guild %s", guild.id, exc_info=True)
        elif action == "delete":
            try:
                await self.bot.db.add_mod_case(
                    guild.id,
                    message.author.id,
                    bot_id,
                    "automod_delete",
                    f"Automod: {reason}",
                    {"source": "automod"},
                )
            except Exception:
                log.warning("Could not record automod delete case in guild %s", guild.id, exc_info=True)

        if action != "log":
            # Try to notify user quietly
            try:
                if deleted:
                    notice = f"{message.author.mention} Your message was removed by automod: **{reason}**"
                else:
                    notice = f"{message.author.mention} Your message was flagged by automod: **{reason}**"
                await message.channel.send(notice, delete_after=6)
            except Exception:
                pass

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message):
        if not message.guild or message.author.bot or message.webhook_id is not None:
            return
        if ALLOWED_GUILD_ID and message.guild.id != ALLOWED_GUILD_ID:
            return
        if not isinstance(message.author, discord.Member):
            return
        cfg = await self._get_config(message.guild.id)
        settings = cfg["settings"]
        if not settings.get("automod_enabled"):
            return

        # whitelist checks
        if message.channel.id in cfg["wl_channels"]:
            return
        if self._is_exempt(message.author, settings, cfg["wl_roles"]):
            return

        content = (message.content or "").strip()
        lower = content.lower()

        # Mention spam
        if settings.get("automod_mentions_enabled"):
            mention_count = len(message.mentions) + len(message.role_mentions)
            if mention_count >= int(settings.get("automod_mention_limit", 5)):
                return await self._take_action(message, f"Mention spam ({mention_count} mentions)", settings)

        # Invite links
        if settings.get("automod_invites_enabled") and INVITE_RE.search(lower):
            return await self._take_action(message, "Discord invite link is not allowed", settings)

        # External links
        if settings.get("automod_links_enabled") and URL_RE.search(lower):
            return await self._take_action(message, "Links are not allowed in this channel", settings)

        # Excessive capitals
        if settings.get("automod_caps_enabled") and content:
            letters = [c for c in content if c.isalpha()]
            if len(letters) >= 10:
                upper = sum(1 for c in letters if c.isupper())
                if upper / len(letters) >= 0.7:
                    return await self._take_action(message, "Excessive capital letters", settings)

        # Bad words
        if settings.get("automod_badwords_enabled") and lower:
            for pattern in cfg["words"]:
                if pattern.search(lower):
                    return await self._take_action(message, "Message contained a blocked word", settings)

        # Spam / flood
        if settings.get("automod_spam_enabled"):
            key = (message.guild.id, message.author.id)
            now = time.monotonic()
            dq = self.msg_history[key]
            dq.append(now)
            window = int(settings.get("automod_spam_seconds", 7))
            limit = int(settings.get("automod_spam_messages", 5))
            # prune
            while dq and now - dq[0] > window:
                dq.popleft()
            if len(dq) >= limit:
                dq.clear()
                return await self._take_action(message, f"Message flood ({limit} messages in {window}s)", settings)

        # Duplicate messages
        if settings.get("automod_duplicate_enabled") and lower and len(lower) >= 5:
            key = (message.guild.id, message.author.id)
            dh = self.duplicate_history[key]
            dh.append(lower)
            dup_limit = int(settings.get("automod_duplicate_messages", 3))
            if len(dh) >= dup_limit and all(m == lower for m in list(dh)[-dup_limit:]):
                dh.clear()
                return await self._take_action(message, f"Repeated message spam ({dup_limit} identical messages)", settings)

    # ---------- anti-raid (join monitor) ----------
    @commands.Cog.listener()
    async def on_member_join(self, member: discord.Member):
        if ALLOWED_GUILD_ID and member.guild.id != ALLOWED_GUILD_ID:
            return
        cfg = await self._get_config(member.guild.id)
        settings = cfg["settings"]
        if not settings.get("raid_protection_enabled"):
            return
        now = time.monotonic()
        dq = self.join_history[member.guild.id]
        dq.append(now)
        # compute joins in last 20 seconds
        while dq and now - dq[0] > 20:
            dq.popleft()

        # Suspicious account age flag (log only, no auto-ban)
        account_age = (discord.utils.utcnow() - member.created_at).total_seconds()
        if account_age < 60 * 60 * 24:  # < 1 day old
            embed = warning_embed("Suspicious New Account", f"{member.mention} (`{member.id}`) joined with a very new account.\nAccount created: <t:{int(member.created_at.timestamp())}:R>")
            await send_log(self.bot, member.guild, "member", embed)

        if len(dq) >= 8:
            embed = warning_embed("Possible Raid Detected", f"Detected **{len(dq)} joins** in 20 seconds. Raid protection mode is enabled.\nI am **not** auto-banning anyone to avoid false positives. Please review the recent joins.")
            await send_log(self.bot, member.guild, "mod", embed)
            # notify in system channel if possible
            try:
                ch = member.guild.system_channel
                if ch and ch.permissions_for(member.guild.me).send_messages:
                    await ch.send(embed=embed)
            except Exception:
                pass


async def setup(bot: commands.Bot):
    await bot.add_cog(Automod(bot))
