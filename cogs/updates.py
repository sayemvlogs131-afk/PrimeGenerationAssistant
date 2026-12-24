from __future__ import annotations

import asyncio
import json
import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import discord
from discord import app_commands
from discord.ext import commands

from utils.checks import guild_only, is_admin
from utils.embeds import (
    base_embed,
    error_embed,
    info_embed,
    success_embed,
    warning_embed,
)

log = logging.getLogger("prime-bot")

CHANGELOG_PATH = Path(__file__).resolve().parent.parent / "CHANGELOG.json"
EMBED_COLOR = 0x5865F2
FIELD_LIMIT = 1024
NO_MENTIONS = discord.AllowedMentions.none()
RETRY_DELAYS = (15.0, 60.0, 180.0)


@dataclass(frozen=True, slots=True)
class Release:
    version: str
    date: str = ""
    title: str = ""
    summary: str = ""
    added: tuple[str, ...] = ()
    improved: tuple[str, ...] = ()
    fixed: tuple[str, ...] = ()
    changed: tuple[str, ...] = ()


def _clean_text(value: Any, limit: int = 300) -> str:
    if not isinstance(value, str):
        return ""
    return " ".join(value.split())[:limit]


def _clean_items(value: Any) -> tuple[str, ...]:
    if isinstance(value, str):
        values: list[Any] = [value]
    elif isinstance(value, (list, tuple)):
        values = list(value)
    else:
        return ()
    items: list[str] = []
    for raw in values:
        text = _clean_text(raw)
        if text:
            items.append(text)
    return tuple(items)


def _parse_releases(data: Any) -> list[Release]:
    if isinstance(data, dict):
        raw_releases = data.get("releases")
    else:
        raw_releases = data
    if not isinstance(raw_releases, list):
        raise ValueError("CHANGELOG.json must contain a 'releases' list")

    releases: list[Release] = []
    seen: set[str] = set()
    for raw in raw_releases:
        if not isinstance(raw, dict):
            continue
        version = _clean_text(raw.get("version"), 32)
        if not version:
            log.warning("Skipping update entry without a version")
            continue
        if version in seen:
            log.warning("Skipping duplicate update version: %s", version)
            continue
        seen.add(version)
        releases.append(
            Release(
                version=version,
                date=_clean_text(raw.get("date"), 32),
                title=_clean_text(raw.get("title"), 120),
                summary=_clean_text(raw.get("summary"), 500),
                added=_clean_items(raw.get("added")),
                improved=_clean_items(raw.get("improved")),
                fixed=_clean_items(raw.get("fixed")),
                changed=_clean_items(raw.get("changed")),
            )
        )
    return releases


def load_releases(path: Path | None = None) -> list[Release]:
    """Load releases newest-first from the tracked changelog file."""
    source = path or CHANGELOG_PATH
    try:
        data = json.loads(source.read_text(encoding="utf-8"))
    except FileNotFoundError:
        log.warning("Update changelog not found at %s", source)
        return []
    except (OSError, ValueError) as exc:
        log.error("Could not read update changelog at %s: %s", source, exc)
        return []
    try:
        return _parse_releases(data)
    except ValueError as exc:
        log.error("Invalid update changelog at %s: %s", source, exc)
        return []


def pending_releases(releases: list[Release], last_announced: str | None) -> list[Release]:
    """Return releases that should be announced, oldest-first."""
    if not releases:
        return []
    latest = releases[0]
    if not last_announced:
        return [latest]
    if last_announced == latest.version:
        return []
    versions = [release.version for release in releases]
    if last_announced in versions:
        index = versions.index(last_announced)
        return list(reversed(releases[:index]))
    # Unknown previous version: only post the current release instead of flooding history.
    return [latest]


def _format_items(items: tuple[str, ...]) -> str:
    lines = [f"• {item}" for item in items if item]
    text = "\n".join(lines)
    if len(text) <= FIELD_LIMIT:
        return text
    cut = text[: FIELD_LIMIT - 1].rstrip()
    return f"{cut}…"


def build_update_embed(release: Release) -> discord.Embed:
    """Build a public update embed without any personal bot details."""
    heading = release.title or "Bot Updated"
    summary = release.summary or "New improvements are now live."
    description = f"{heading}\n{summary}"
    if release.date:
        description += f"\n\n**Released:** {release.date}"

    embed = base_embed(
        f"🆕 Update Notes • v{release.version}",
        description,
        color=EMBED_COLOR,
    )
    for name, items in (
        ("✨ Added", release.added),
        ("🚀 Improved", release.improved),
        ("🔧 Fixed", release.fixed),
        ("♻️ Changed", release.changed),
    ):
        if items:
            embed.add_field(name=name, value=_format_items(items), inline=False)
    return embed


def _is_text_channel(channel: Any) -> bool:
    return isinstance(channel, (discord.TextChannel, discord.Thread))


def _can_send_update_embed(channel: Any, guild: discord.Guild | None) -> bool:
    if not _is_text_channel(channel):
        return False
    if guild is None:
        return True
    me = guild.me
    if me is None:
        return True
    perms = channel.permissions_for(me)
    return bool(perms.send_messages and perms.embed_links)


class Updates(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self._announce_lock = asyncio.Lock()
        self._announce_task: asyncio.Task[Any] | None = None

    updates = app_commands.Group(
        name="updates",
        description="Automatic bot update announcements.",
    )

    async def cog_unload(self) -> None:
        if self._announce_task is not None and not self._announce_task.done():
            self._announce_task.cancel()
        self._announce_task = None

    def _start_announce_task(self) -> None:
        if self._announce_task is not None and not self._announce_task.done():
            return
        self._announce_task = asyncio.create_task(
            self._announce_with_retries(),
            name="update-announcements",
        )

    @commands.Cog.listener()
    async def on_ready(self) -> None:
        self._start_announce_task()

    async def _announce_with_retries(self) -> None:
        try:
            failed = await self.announce_pending_updates()
            for attempt, delay in enumerate(RETRY_DELAYS, start=1):
                if not failed:
                    return
                log.warning(
                    "Update announcement attempt %d failed for guild(s) %s; retrying in %.0fs",
                    attempt,
                    ", ".join(str(gid) for gid in failed),
                    delay,
                )
                await asyncio.sleep(delay)
                failed = await self.announce_pending_updates()
            if failed:
                log.error(
                    "Update announcement still pending for guild(s) %s after retries; "
                    "it will retry on the next restart.",
                    ", ".join(str(gid) for gid in failed),
                )
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("Update announcement task failed")

    async def announce_pending_updates(self) -> list[int]:
        """Post unseen releases to every guild with an update channel configured."""
        failed: list[int] = []
        releases = load_releases()
        if not releases:
            return failed

        async with self._announce_lock:
            for guild in list(self.bot.guilds):
                try:
                    settings = await self.bot.db.get_guild_settings(guild.id)
                    channel_id = settings.get("update_channel_id")
                    if not channel_id:
                        continue
                    pending = pending_releases(releases, settings.get("update_last_version"))
                    if not pending:
                        continue

                    channel = guild.get_channel(int(channel_id))
                    if channel is None:
                        try:
                            channel = await self.bot.fetch_channel(int(channel_id))
                        except (discord.NotFound, discord.Forbidden):
                            channel = None
                    if not _is_text_channel(channel):
                        log.warning(
                            "Update channel %s for guild %s is missing or not a text channel",
                            channel_id,
                            guild.id,
                        )
                        continue

                    for release in pending:
                        await channel.send(
                            embed=build_update_embed(release),
                            allowed_mentions=NO_MENTIONS,
                        )
                        await self.bot.db.set_guild_setting(
                            guild.id,
                            "update_last_version",
                            release.version,
                        )
                        log.info(
                            "Announced update v%s in guild %s channel %s",
                            release.version,
                            guild.id,
                            channel_id,
                        )
                except Exception:
                    log.exception("Failed to announce update in guild %s", guild.id)
                    failed.append(guild.id)
        return failed

    @updates.command(name="channel", description="Set the channel for automatic bot update announcements.")
    @app_commands.describe(channel="Channel where update notes will be posted")
    @guild_only()
    @is_admin()
    @app_commands.checks.cooldown(3, 10.0, key=lambda i: (i.guild_id, i.user.id))
    async def updates_channel(self, interaction: discord.Interaction, channel: discord.TextChannel):
        guild = interaction.guild
        assert guild is not None
        if not _can_send_update_embed(channel, guild):
            await interaction.response.send_message(
                embed=error_embed(
                    "Missing Permissions",
                    f"I need **Send Messages** and **Embed Links** in {channel.mention} to post update notes.",
                ),
                ephemeral=True,
            )
            return

        await interaction.response.defer(ephemeral=True)
        db = self.bot.db
        posted_latest = False
        send_error: Exception | None = None
        latest: Release | None = None

        async with self._announce_lock:
            previous = await db.get_guild_settings(guild.id)
            old_channel_id = previous.get("update_channel_id")
            old_version = previous.get("update_last_version")

            await db.set_guild_setting(guild.id, "update_channel_id", channel.id)

            releases = load_releases()
            latest = releases[0] if releases else None
            should_post_latest = bool(
                latest
                and (str(old_channel_id or "") != str(channel.id) or old_version != latest.version)
            )
            if should_post_latest and latest is not None:
                # Clear first so a failed post is retried automatically on startup.
                await db.set_guild_setting(guild.id, "update_last_version", None)
                try:
                    await channel.send(
                        embed=build_update_embed(latest),
                        allowed_mentions=NO_MENTIONS,
                    )
                    await db.set_guild_setting(guild.id, "update_last_version", latest.version)
                    posted_latest = True
                    log.info(
                        "Update channel configured in guild %s channel %s and latest update posted",
                        guild.id,
                        channel.id,
                    )
                except Exception as exc:
                    send_error = exc
                    log.warning(
                        "Update channel saved for guild %s but posting latest notes failed: %s",
                        guild.id,
                        exc,
                    )

        if send_error is not None:
            embed = warning_embed(
                "Update Channel Saved",
                f"Update announcements will use {channel.mention}, but I could not post the latest notes yet.\n"
                "I will retry automatically. Please check my **Send Messages** and **Embed Links** permissions.",
            )
        elif posted_latest:
            embed = success_embed(
                "Update Channel Set",
                f"Update announcements will be posted in {channel.mention}.\n"
                "The latest update notes were posted there. Future updates will be announced automatically — "
                "no mentions or pings.",
            )
        elif latest is None:
            embed = warning_embed(
                "Update Channel Set",
                f"Update announcements will use {channel.mention}, but no update notes were found right now.",
            )
        else:
            embed = success_embed(
                "Update Channel Set",
                f"Update announcements are already configured for {channel.mention}.\n"
                "Future updates will be posted automatically — no mentions or pings.",
            )
        await interaction.followup.send(embed=embed, ephemeral=True)

    @updates.command(name="disable", description="Disable automatic bot update announcements.")
    @guild_only()
    @is_admin()
    @app_commands.checks.cooldown(3, 10.0, key=lambda i: (i.guild_id, i.user.id))
    async def updates_disable(self, interaction: discord.Interaction):
        gid = interaction.guild_id
        assert gid is not None
        async with self._announce_lock:
            await self.bot.db.set_guild_setting(gid, "update_channel_id", None)
            await self.bot.db.set_guild_setting(gid, "update_last_version", None)
        await interaction.response.send_message(
            embed=success_embed(
                "Update Announcements Disabled",
                "Automatic update announcements have been turned off for this server.",
            ),
            ephemeral=True,
        )

    @updates.command(name="latest", description="Preview the latest bot update notes.")
    @app_commands.checks.cooldown(3, 10.0, key=lambda i: i.user.id)
    async def updates_latest(self, interaction: discord.Interaction):
        releases = load_releases()
        if not releases:
            await interaction.response.send_message(
                embed=error_embed("No Update Notes", "No update notes are available right now."),
                ephemeral=True,
            )
            return
        await interaction.response.send_message(
            embed=build_update_embed(releases[0]),
            ephemeral=True,
            allowed_mentions=NO_MENTIONS,
        )

    @updates.command(name="status", description="Show the update-announcement channel and version status.")
    @guild_only()
    @is_admin()
    @app_commands.checks.cooldown(3, 10.0, key=lambda i: (i.guild_id, i.user.id))
    async def updates_status(self, interaction: discord.Interaction):
        gid = interaction.guild_id
        assert gid is not None
        settings = await self.bot.db.get_guild_settings(gid)
        channel_id = settings.get("update_channel_id")
        last_version = settings.get("update_last_version")
        releases = load_releases()
        latest_version = releases[0].version if releases else None
        channel_text = f"<#{channel_id}>" if channel_id else "`Not configured`"
        embed = info_embed(
            "Update Announcements",
            "Automatic update announcements status for this server.",
        )
        embed.add_field(name="📢 Channel", value=channel_text, inline=True)
        embed.add_field(
            name="🏷️ Latest Release",
            value=f"`v{latest_version}`" if latest_version else "`None`",
            inline=True,
        )
        embed.add_field(
            name="✅ Last Announced",
            value=f"`v{last_version}`" if last_version else "`Not announced yet`",
            inline=True,
        )
        embed.add_field(
            name="🔕 Mentions",
            value="Disabled — embeds only, no pings or mentions.",
            inline=False,
        )
        if not channel_id:
            embed.add_field(
                name="Setup",
                value="Run `/updates channel` to choose a channel and enable automatic announcements.",
                inline=False,
            )
        await interaction.response.send_message(embed=embed, ephemeral=True)


async def setup(bot: commands.Bot):
    await bot.add_cog(Updates(bot))
