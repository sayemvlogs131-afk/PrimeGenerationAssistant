from __future__ import annotations

import asyncio
import json
import logging
import random
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime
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
from utils.helpers import parse_duration
from utils.logging_utils import send_log

log = logging.getLogger("prime-bot")

GIVEAWAY_CUSTOM_ID = "pg:giveaway:enter"
ENTRY_EMOJI = "🎉"
ENTRY_SOURCE_BUTTON = "button"
ENTRY_SOURCE_REACTION = "reaction"


def parse_end_time(duration: str) -> datetime | None:
    td = parse_duration(duration)
    if not td:
        return None
    if td.total_seconds() < 10 or td.total_seconds() > 60 * 60 * 24 * 30:
        return None
    return datetime.now(UTC) + td


def _utcnow() -> datetime:
    return datetime.now(UTC)


def _parse_iso(value: Any) -> datetime | None:
    try:
        dt = datetime.fromisoformat(str(value))
    except (TypeError, ValueError):
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def _row_get(row: Any, key: str, default: Any = None) -> Any:
    try:
        return row[key]
    except (KeyError, IndexError, TypeError):
        return default


def _is_entry_emoji(emoji: Any) -> bool:
    if emoji is None:
        return False
    try:
        if getattr(emoji, "id", None) is not None:
            return False
        name = getattr(emoji, "name", None)
        if name is not None:
            return str(name) == ENTRY_EMOJI
        return str(emoji) == ENTRY_EMOJI
    except Exception:
        return False


def _parse_winner_ids(row: Any) -> list[int]:
    raw = _row_get(row, "winner_ids")
    if not raw:
        return []
    try:
        data = json.loads(raw)
    except (TypeError, ValueError):
        return []
    if not isinstance(data, list):
        return []
    winners: list[int] = []
    for value in data:
        try:
            winners.append(int(value))
        except (TypeError, ValueError):
            continue
    return winners


class GiveawayTransientError(RuntimeError):
    """Temporary Discord/network failure. The action should be retried."""


@dataclass(slots=True)
class SyncOutcome:
    giveaway_id: int
    guild_id: int
    channel_id: int
    added: int = 0
    total: int = 0
    message_found: bool = True
    ended: bool = False
    winners: list[int] = field(default_factory=list)


class GiveawayView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(label="Enter Giveaway", style=discord.ButtonStyle.success, emoji="🎉", custom_id=GIVEAWAY_CUSTOM_ID)
    async def enter(self, interaction: discord.Interaction, button: discord.ui.Button):
        cog = interaction.client.get_cog("Giveaways")
        if cog:
            await cog.handle_enter(interaction)  # type: ignore


class Giveaways(commands.Cog):
    """Giveaways with durable entries.

    Entries survive bot outages:
    * every giveaway message has an Enter button **and** a reaction entry option;
    * live button clicks and reactions are stored immediately;
    * when the bot reconnects (or every 5 minutes while online) it re-reads the
      reactions on all active giveaway messages and adds any entries it missed;
    * expired giveaways are reconciled *before* winners are drawn, so entries
      made while the bot was offline are officially counted.
    """

    MAINTENANCE_INTERVAL = 2.0
    CATCH_UP_DELAY = 2.0
    SYNC_INTERVAL = 300.0
    RETRY_MIN = 5.0
    RETRY_MAX = 60.0

    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self._shutting_down = False
        self._maintenance_task: asyncio.Task[Any] | None = None
        self._catch_up_task: asyncio.Task[Any] | None = None
        self._catch_up_pending: str | None = None
        self._locks: dict[int, asyncio.Lock] = {}
        self._retry_after: dict[int, float] = {}
        self._retry_failures: dict[int, int] = {}
        self._last_periodic_sync = time.monotonic()

    # ---------- cog lifecycle ----------

    async def cog_load(self) -> None:
        self.bot.add_view(GiveawayView())
        self._maintenance_task = asyncio.create_task(self._maintenance_loop(), name="giveaway-maintenance")

    async def cog_unload(self) -> None:
        self._shutting_down = True
        for attr in ("_maintenance_task", "_catch_up_task"):
            task = getattr(self, attr)
            if task is not None:
                task.cancel()
                setattr(self, attr, None)

    def _lock_for(self, giveaway_id: int) -> asyncio.Lock:
        lock = self._locks.get(giveaway_id)
        if lock is None:
            lock = asyncio.Lock()
            self._locks[giveaway_id] = lock
        return lock

    def _gateway_alive(self) -> bool:
        if self._shutting_down or self.bot.is_closed() or not self.bot.is_ready():
            return False
        ws = getattr(self.bot, "ws", None)
        if ws is None or not getattr(ws, "open", False):
            return False
        return not (hasattr(ws, "session_id") and not getattr(ws, "session_id", None))

    # ---------- database helpers ----------

    async def _entry_count(self, giveaway_id: int) -> int:
        row = await self.bot.db.fetchone(
            "SELECT COUNT(*) AS c FROM giveaway_entries WHERE giveaway_id = ?",
            (giveaway_id,),
        )
        return int(row["c"] or 0) if row else 0

    async def _insert_entry_once(self, giveaway_id: int, user_id: int, source: str) -> bool:
        existing = await self.bot.db.fetchone(
            "SELECT 1 FROM giveaway_entries WHERE giveaway_id = ? AND user_id = ?",
            (giveaway_id, user_id),
        )
        if existing:
            return False
        await self.bot.db.execute(
            "INSERT OR IGNORE INTO giveaway_entries (giveaway_id, user_id, source, entered_at) "
            "VALUES (?, ?, ?, ?)",
            (giveaway_id, user_id, source, _utcnow().isoformat()),
        )
        return True

    # ---------- Discord helpers ----------

    async def _fetch_message(
        self,
        channel: Any,
        message_id: int,
    ) -> discord.Message | None:
        try:
            return await channel.fetch_message(message_id)
        except discord.NotFound:
            return None
        except discord.Forbidden:
            log.warning("Missing permission to read giveaway message %s.", message_id)
            return None
        except discord.HTTPException as exc:
            status = getattr(exc, "status", 0)
            if status == 404:
                return None
            if status == 403:
                log.warning("Forbidden while reading giveaway message %s.", message_id)
                return None
            raise GiveawayTransientError(
                f"Discord HTTP {status} while fetching giveaway message"
            ) from exc
        except Exception as exc:
            raise GiveawayTransientError(
                f"Network error while fetching giveaway message: {type(exc).__name__}: {exc}"
            ) from exc

    async def _eligible_member(self, guild: discord.Guild, user_id: int) -> bool:
        member = guild.get_member(user_id)
        if member is None:
            try:
                member = await guild.fetch_member(user_id)
            except (discord.NotFound, discord.Forbidden):
                return False
            except discord.HTTPException as exc:
                raise GiveawayTransientError(
                    f"Discord HTTP {getattr(exc, 'status', 0)} while checking giveaway entrant"
                ) from exc
            except Exception as exc:
                raise GiveawayTransientError(
                    f"Network error while checking giveaway entrant: {type(exc).__name__}: {exc}"
                ) from exc
        return not getattr(member, "bot", False)

    async def _sync_reactions_locked(
        self,
        row: Any,
        guild: discord.Guild,
        msg: discord.Message,
        *,
        add_reaction_if_missing: bool = True,
    ) -> tuple[int, int]:
        """Import reaction entries from a giveaway message. Returns (added, total)."""
        giveaway_id = int(row["id"])
        rows = await self.bot.db.fetchall(
            "SELECT user_id FROM giveaway_entries WHERE giveaway_id = ?",
            (giveaway_id,),
        )
        existing = {int(r["user_id"]) for r in rows}
        added = 0
        found_reaction = False
        complete_read = True
        reactor_ids: set[int] = set()
        bot_id = self.bot.user.id if self.bot.user else None

        for reaction in list(getattr(msg, "reactions", None) or []):
            if not _is_entry_emoji(getattr(reaction, "emoji", None)):
                continue
            found_reaction = True
            try:
                async for user in reaction.users():
                    if user.id == bot_id or getattr(user, "bot", False):
                        continue
                    reactor_ids.add(user.id)
                    if user.id in existing:
                        continue
                    if not await self._eligible_member(guild, user.id):
                        continue
                    existing.add(user.id)
                    await self.bot.db.execute(
                        "INSERT OR IGNORE INTO giveaway_entries "
                        "(giveaway_id, user_id, source, entered_at) VALUES (?, ?, ?, ?)",
                        (giveaway_id, user.id, ENTRY_SOURCE_REACTION, _utcnow().isoformat()),
                    )
                    added += 1
            except discord.NotFound:
                complete_read = False
                break
            except discord.Forbidden as exc:
                complete_read = False
                log.warning("Missing permission to read reactions for giveaway %s: %s", giveaway_id, exc)
                break
            except discord.HTTPException as exc:
                status = getattr(exc, "status", 0)
                if status in (403, 404):
                    complete_read = False
                    log.warning("Could not read reactions for giveaway %s (HTTP %s).", giveaway_id, status)
                    break
                raise GiveawayTransientError(
                    f"Discord HTTP {status} while reading giveaway reactions"
                ) from exc
            except GiveawayTransientError:
                raise
            except Exception as exc:
                raise GiveawayTransientError(
                    f"Network error while reading giveaway reactions: {type(exc).__name__}: {exc}"
                ) from exc

        if complete_read:
            # Reaction entries are backed by the reaction itself: if someone
            # removed their reaction while the bot was offline, prune the stale
            # reaction-sourced entry during reconciliation. Button entries are
            # durable and are never pruned here.
            stale_rows = await self.bot.db.fetchall(
                "SELECT user_id FROM giveaway_entries WHERE giveaway_id = ? AND source = ?",
                (giveaway_id, ENTRY_SOURCE_REACTION),
            )
            stale_ids = [int(r["user_id"]) for r in stale_rows if int(r["user_id"]) not in reactor_ids]
            for user_id in stale_ids:
                cur = await self.bot.db.execute(
                    "DELETE FROM giveaway_entries WHERE giveaway_id = ? AND user_id = ? AND source = ?",
                    (giveaway_id, user_id, ENTRY_SOURCE_REACTION),
                )
                if getattr(cur, "rowcount", 1) > 0:
                    existing.discard(user_id)

        if not found_reaction and add_reaction_if_missing:
            try:
                await msg.add_reaction(ENTRY_EMOJI)
            except discord.Forbidden:
                log.warning(
                    "Missing Add Reactions permission for giveaway message %s.",
                    getattr(msg, "id", "?"),
                )
            except discord.HTTPException as exc:
                log.warning(
                    "Could not add entry reaction to giveaway message %s: %s",
                    getattr(msg, "id", "?"),
                    exc,
                )
        return added, len(existing)

    def _ended_embed(self, row: Any, winners: list[int], entries_count: int) -> discord.Embed:
        embed = base_embed(
            "🎉 Giveaway Ended",
            f"**Prize:** {_row_get(row, 'prize')}\n"
            f"**Entries:** {entries_count}\n"
            f"**Hosted by:** <@{_row_get(row, 'host_id')}>",
            hero=False,
        )
        if winners:
            embed.add_field(name="Winner(s)", value=", ".join(f"<@{w}>" for w in winners), inline=False)
        else:
            embed.add_field(name="Winner(s)", value="No valid entries.", inline=False)
        return embed

    async def _pick_winners(
        self,
        giveaway_id: int,
        count: int,
        *,
        exclude: set[int] | None = None,
    ) -> list[int]:
        rows = await self.bot.db.fetchall(
            "SELECT user_id FROM giveaway_entries WHERE giveaway_id = ?",
            (giveaway_id,),
        )
        users = [int(r["user_id"]) for r in rows]
        if exclude:
            # Never fall back to previous winners when rerolling.
            users = [u for u in users if u not in exclude]
        if not users:
            return []
        count = max(1, int(count))
        if len(users) <= count:
            random.shuffle(users)
            return users
        return random.sample(users, count)

    # ---------- reconciliation / ending ----------

    async def reconcile_giveaway(
        self,
        giveaway_id: int,
        *,
        reason: str = "sync",
    ) -> SyncOutcome | None:
        """Re-read reactions on an active giveaway and store any missed entries."""
        async with self._lock_for(giveaway_id):
            row = await self.bot.db.fetchone("SELECT * FROM giveaways WHERE id = ?", (giveaway_id,))
            if not row:
                return None
            guild_id = int(row["guild_id"])
            channel_id = int(row["channel_id"])
            total = await self._entry_count(giveaway_id)
            if int(row["ended"]) == 1:
                return SyncOutcome(
                    giveaway_id=giveaway_id,
                    guild_id=guild_id,
                    channel_id=channel_id,
                    total=total,
                    ended=True,
                    winners=_parse_winner_ids(row),
                    message_found=False,
                )
            guild = self.bot.get_guild(guild_id)
            if guild is None:
                return SyncOutcome(
                    giveaway_id=giveaway_id,
                    guild_id=guild_id,
                    channel_id=channel_id,
                    total=total,
                    message_found=False,
                )
            channel = guild.get_channel(channel_id)
            if channel is None or not hasattr(channel, "fetch_message"):
                return SyncOutcome(
                    giveaway_id=giveaway_id,
                    guild_id=guild_id,
                    channel_id=channel_id,
                    total=total,
                    message_found=False,
                )
            msg = await self._fetch_message(channel, int(row["message_id"]))
            if msg is None:
                return SyncOutcome(
                    giveaway_id=giveaway_id,
                    guild_id=guild_id,
                    channel_id=channel_id,
                    total=total,
                    message_found=False,
                )
            added, total = await self._sync_reactions_locked(row, guild, msg)
            if added:
                log.info(
                    "Giveaway %s reconciled (%s): %d new entries, %d total.",
                    giveaway_id,
                    reason,
                    added,
                    total,
                )
            return SyncOutcome(
                giveaway_id=giveaway_id,
                guild_id=guild_id,
                channel_id=channel_id,
                added=added,
                total=total,
                message_found=True,
            )

    async def end_giveaway_by_id(
        self,
        giveaway_id: int,
        *,
        trigger: str = "deadline",
        announce_channel: bool = True,
    ) -> SyncOutcome | None:
        async with self._lock_for(giveaway_id):
            return await self._end_giveaway_locked(
                giveaway_id,
                trigger=trigger,
                announce_channel=announce_channel,
            )

    async def _end_giveaway_locked(
        self,
        giveaway_id: int,
        *,
        trigger: str,
        announce_channel: bool,
    ) -> SyncOutcome | None:
        row = await self.bot.db.fetchone("SELECT * FROM giveaways WHERE id = ?", (giveaway_id,))
        if not row:
            return None
        guild_id = int(row["guild_id"])
        channel_id = int(row["channel_id"])
        if int(row["ended"]) == 1:
            return SyncOutcome(
                giveaway_id=giveaway_id,
                guild_id=guild_id,
                channel_id=channel_id,
                total=await self._entry_count(giveaway_id),
                ended=True,
                winners=_parse_winner_ids(row),
                message_found=False,
            )

        guild = self.bot.get_guild(guild_id)
        if guild is None:
            log.warning("Cannot end giveaway %s yet: guild %s is not available.", giveaway_id, guild_id)
            return None

        channel = guild.get_channel(channel_id)
        msg: discord.Message | None = None
        added = 0
        total = await self._entry_count(giveaway_id)

        if channel is None or not hasattr(channel, "fetch_message"):
            log.warning(
                "Giveaway %s channel %s is unavailable; ending with stored entries.",
                giveaway_id,
                channel_id,
            )
        else:
            msg = await self._fetch_message(channel, int(row["message_id"]))
            if msg is not None:
                # Always reconcile reactions BEFORE drawing winners so entries
                # made while the bot was offline are officially counted.
                added, total = await self._sync_reactions_locked(
                    row,
                    guild,
                    msg,
                    add_reaction_if_missing=False,
                )
            else:
                log.warning(
                    "Giveaway %s message %s is missing; ending with stored entries.",
                    giveaway_id,
                    row["message_id"],
                )

        winners = await self._pick_winners(giveaway_id, int(row["winners_count"] or 1))
        ended_at = _utcnow().isoformat()
        cur = await self.bot.db.execute(
            "UPDATE giveaways SET ended = 1, ended_at = ?, winner_ids = ? WHERE id = ? AND ended = 0",
            (ended_at, json.dumps(winners), giveaway_id),
        )
        if getattr(cur, "rowcount", 1) == 0:
            # Another process (e.g. PRIME CONTROL) ended it first; do not
            # overwrite its winners or post a second announcement.
            fresh = await self.bot.db.fetchone("SELECT * FROM giveaways WHERE id = ?", (giveaway_id,))
            if not fresh:
                return None
            return SyncOutcome(
                giveaway_id=giveaway_id,
                guild_id=guild_id,
                channel_id=channel_id,
                total=await self._entry_count(giveaway_id),
                ended=True,
                winners=_parse_winner_ids(fresh),
                message_found=msg is not None,
            )

        if msg is not None:
            try:
                await msg.edit(embed=self._ended_embed(row, winners, total), view=None)
            except Exception:
                log.warning("Could not edit ended giveaway message %s", row["message_id"], exc_info=True)

        if announce_channel and channel is not None and hasattr(channel, "send"):
            try:
                if winners:
                    mentions = ", ".join(f"<@{w}>" for w in winners)
                    await channel.send(
                        f"Congratulations {mentions}! You won **{row['prize']}**! ({total} entries)"
                    )
                else:
                    await channel.send(
                        embed=warning_embed(
                            "No Winners",
                            f"No one entered the giveaway for **{row['prize']}**.",
                        )
                    )
            except Exception:
                log.warning("Could not announce giveaway %s results", giveaway_id, exc_info=True)

        log.info("Giveaway %s ended (%s): %d entries, winners=%s", giveaway_id, trigger, total, winners)
        return SyncOutcome(
            giveaway_id=giveaway_id,
            guild_id=guild_id,
            channel_id=channel_id,
            added=added,
            total=total,
            message_found=msg is not None,
            ended=True,
            winners=winners,
        )

    # ---------- background recovery / scheduling ----------

    def _schedule_catch_up(self, reason: str) -> None:
        if self._shutting_down:
            return
        if self._catch_up_task is not None and not self._catch_up_task.done():
            self._catch_up_pending = reason
            return
        self._catch_up_task = asyncio.create_task(self._catch_up_runner(reason), name="giveaway-catch-up")

    async def _catch_up_runner(self, reason: str) -> None:
        try:
            await asyncio.sleep(self.CATCH_UP_DELAY)
            while not self._shutting_down and not self.bot.is_closed():
                current = self._catch_up_pending or reason
                self._catch_up_pending = None
                await self._catch_up(current)
                if not self._catch_up_pending:
                    return
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("Giveaway catch-up runner failed")

    async def _catch_up(self, reason: str) -> None:
        if not self._gateway_alive():
            return
        rows = await self.bot.db.fetchall("SELECT * FROM giveaways WHERE ended = 0 ORDER BY id ASC")
        notices: dict[int, int] = {}
        for row in rows:
            if self._shutting_down or self.bot.is_closed():
                return
            giveaway_id = int(row["id"])
            ends_at = _parse_iso(_row_get(row, "ends_at"))
            try:
                if ends_at is not None and ends_at <= _utcnow():
                    outcome = await self.end_giveaway_by_id(giveaway_id, trigger=f"catch-up:{reason}")
                else:
                    outcome = await self.reconcile_giveaway(giveaway_id, reason=reason)
            except GiveawayTransientError as exc:
                log.warning("Giveaway catch-up (%s) deferred for %s: %s", reason, giveaway_id, exc)
                continue
            except Exception:
                log.exception("Giveaway catch-up (%s) failed for %s", reason, giveaway_id)
                continue
            if outcome is not None and not outcome.ended and outcome.added > 0:
                notices[outcome.channel_id] = notices.get(outcome.channel_id, 0) + outcome.added

        self._last_periodic_sync = time.monotonic()
        if notices:
            log.info(
                "Giveaway catch-up (%s) recovered %d entries across %d channel(s).",
                reason,
                sum(notices.values()),
                len(notices),
            )
            if reason in ("ready", "resumed"):
                for channel_id, count in notices.items():
                    channel = self.bot.get_channel(channel_id)
                    if channel is None or not hasattr(channel, "send"):
                        continue
                    noun = "entry" if count == 1 else "entries"
                    try:
                        await channel.send(
                            f"🔄 **Giveaway Sync:** Counted **{count}** new {noun} made while I was offline."
                        )
                    except Exception:
                        log.warning("Could not send giveaway sync notice in channel %s", channel_id, exc_info=True)

    async def _maintenance_loop(self) -> None:
        try:
            while not self._shutting_down:
                await asyncio.sleep(self.MAINTENANCE_INTERVAL)
                if self._shutting_down:
                    return
                try:
                    await self._maintenance_tick()
                except asyncio.CancelledError:
                    raise
                except Exception:
                    log.exception("Giveaway maintenance tick failed")
        except asyncio.CancelledError:
            return

    def _note_retry(self, giveaway_id: int, exc: Exception) -> None:
        failures = self._retry_failures.get(giveaway_id, 0) + 1
        self._retry_failures[giveaway_id] = failures
        delay = min(self.RETRY_MAX, self.RETRY_MIN * (2 ** min(failures - 1, 4)))
        self._retry_after[giveaway_id] = time.monotonic() + delay
        log.warning("Giveaway %s end deferred for %.0fs: %s", giveaway_id, delay, exc)

    def _clear_retry(self, giveaway_id: int) -> None:
        self._retry_after.pop(giveaway_id, None)
        self._retry_failures.pop(giveaway_id, None)

    async def _maintenance_tick(self) -> None:
        if not self._gateway_alive():
            return
        rows = await self.bot.db.fetchall("SELECT * FROM giveaways WHERE ended = 0 ORDER BY id ASC")
        now_dt = _utcnow()
        now = time.monotonic()

        due_ids: list[int] = []
        for row in rows:
            ends_at = _parse_iso(_row_get(row, "ends_at"))
            if ends_at is not None and ends_at <= now_dt:
                due_ids.append(int(row["id"]))

        for giveaway_id in due_ids:
            if now < self._retry_after.get(giveaway_id, 0.0):
                continue
            try:
                outcome = await self.end_giveaway_by_id(giveaway_id, trigger="deadline")
                if outcome is None:
                    still_active = await self.bot.db.fetchone(
                        "SELECT 1 FROM giveaways WHERE id = ? AND ended = 0",
                        (giveaway_id,),
                    )
                    if still_active:
                        # e.g. the guild is unavailable: back off instead of
                        # retrying (and logging) every couple of seconds.
                        self._note_retry(giveaway_id, RuntimeError("guild or channel unavailable"))
                    else:
                        self._clear_retry(giveaway_id)
                elif outcome.ended:
                    self._clear_retry(giveaway_id)
            except GiveawayTransientError as exc:
                self._note_retry(giveaway_id, exc)
            except Exception as exc:
                log.exception("Failed to end expired giveaway %s", giveaway_id)
                self._note_retry(giveaway_id, exc)

        now = time.monotonic()
        if now - self._last_periodic_sync < self.SYNC_INTERVAL:
            return
        self._last_periodic_sync = now
        for row in rows:
            giveaway_id = int(row["id"])
            ends_at = _parse_iso(_row_get(row, "ends_at"))
            if ends_at is not None and ends_at <= now_dt:
                continue
            if now < self._retry_after.get(giveaway_id, 0.0):
                continue
            try:
                await self.reconcile_giveaway(giveaway_id, reason="periodic")
            except GiveawayTransientError as exc:
                log.warning("Giveaway periodic sync deferred for %s: %s", giveaway_id, exc)
            except Exception:
                log.exception("Giveaway periodic sync failed for %s", giveaway_id)

    # ---------- gateway events ----------

    @commands.Cog.listener()
    async def on_ready(self) -> None:
        self._schedule_catch_up("ready")

    @commands.Cog.listener()
    async def on_resumed(self) -> None:
        self._schedule_catch_up("resumed")

    @commands.Cog.listener()
    async def on_raw_reaction_add(self, payload: discord.RawReactionActionEvent) -> None:
        if self._shutting_down or payload.guild_id is None or self.bot.user is None:
            return
        if payload.user_id == self.bot.user.id or not _is_entry_emoji(payload.emoji):
            return
        member = payload.member
        if member is not None and member.bot:
            return
        row = await self.bot.db.fetchone(
            "SELECT * FROM giveaways WHERE guild_id = ? AND message_id = ?",
            (payload.guild_id, payload.message_id),
        )
        if not row or int(row["ended"]) == 1:
            return
        guild = self.bot.get_guild(payload.guild_id)
        if guild is None:
            return
        if member is None:
            member = guild.get_member(payload.user_id)
        if member is None or member.bot:
            return
        giveaway_id = int(row["id"])
        async with self._lock_for(giveaway_id):
            current = await self.bot.db.fetchone(
                "SELECT ended FROM giveaways WHERE id = ?",
                (giveaway_id,),
            )
            if not current or int(current["ended"]) == 1:
                return
            await self._insert_entry_once(giveaway_id, payload.user_id, ENTRY_SOURCE_REACTION)

    @commands.Cog.listener()
    async def on_raw_reaction_remove(self, payload: discord.RawReactionActionEvent) -> None:
        if self._shutting_down or payload.guild_id is None or self.bot.user is None:
            return
        if payload.user_id == self.bot.user.id or not _is_entry_emoji(payload.emoji):
            return
        row = await self.bot.db.fetchone(
            "SELECT * FROM giveaways WHERE guild_id = ? AND message_id = ?",
            (payload.guild_id, payload.message_id),
        )
        if not row or int(row["ended"]) == 1:
            return
        giveaway_id = int(row["id"])
        async with self._lock_for(giveaway_id):
            current = await self.bot.db.fetchone(
                "SELECT ended FROM giveaways WHERE id = ?",
                (giveaway_id,),
            )
            if not current or int(current["ended"]) == 1:
                return
            await self.bot.db.execute(
                "DELETE FROM giveaway_entries WHERE giveaway_id = ? AND user_id = ? AND source = ?",
                (giveaway_id, payload.user_id, ENTRY_SOURCE_REACTION),
            )

    # ---------- entry handling ----------

    async def handle_enter(self, interaction: discord.Interaction) -> None:
        if not interaction.guild or not interaction.message:
            return await interaction.response.send_message(
                embed=error_embed("Server Only", "Giveaways can only be used in a server."),
                ephemeral=True,
            )
        row = await self.bot.db.fetchone(
            "SELECT * FROM giveaways WHERE message_id = ?",
            (interaction.message.id,),
        )
        if not row:
            return await interaction.response.send_message(
                embed=error_embed("Giveaway Not Found", "This giveaway is not in the database."),
                ephemeral=True,
            )
        giveaway_id = int(row["id"])
        async with self._lock_for(giveaway_id):
            row = await self.bot.db.fetchone("SELECT * FROM giveaways WHERE id = ?", (giveaway_id,))
            if not row:
                embed = error_embed("Giveaway Not Found", "This giveaway is not in the database.")
            elif int(row["ended"]) == 1:
                embed = warning_embed("Giveaway Ended", "This giveaway has already ended.")
            else:
                existing = await self.bot.db.fetchone(
                    "SELECT source FROM giveaway_entries WHERE giveaway_id = ? AND user_id = ?",
                    (giveaway_id, interaction.user.id),
                )
                if existing and existing["source"] == ENTRY_SOURCE_BUTTON:
                    embed = warning_embed("Already Entered", "You have already entered this giveaway.")
                elif existing:
                    # They previously entered by reacting; clicking the button locks in
                    # the entry so removing the reaction later cannot remove it.
                    await self.bot.db.execute(
                        "UPDATE giveaway_entries SET source = ? WHERE giveaway_id = ? AND user_id = ?",
                        (ENTRY_SOURCE_BUTTON, giveaway_id, interaction.user.id),
                    )
                    embed = success_embed("Entry Confirmed", "You are now entered in this giveaway. Good luck!")
                else:
                    await self._insert_entry_once(giveaway_id, interaction.user.id, ENTRY_SOURCE_BUTTON)
                    embed = success_embed("Entry Confirmed", "You are now entered in this giveaway. Good luck!")
        await interaction.response.send_message(embed=embed, ephemeral=True)

    # ---------- commands ----------

    giveaway = app_commands.Group(name="giveaway", description="Giveaway commands.")

    @giveaway.command(name="create", description="Create a giveaway.")
    @app_commands.describe(duration="Duration (e.g. 10m, 1h, 2d)", winners="Number of winners", prize="Prize", channel="Channel to post in")
    @guild_only()
    @is_admin()
    @app_commands.checks.cooldown(3, 10.0, key=lambda i: (i.guild_id, i.user.id))
    async def create(self, interaction: discord.Interaction, duration: str, winners: app_commands.Range[int, 1, 20], prize: str, channel: discord.TextChannel | None = None):
        assert interaction.guild
        ends_at = parse_end_time(duration)
        if not ends_at:
            return await interaction.response.send_message(
                embed=error_embed("Invalid Duration", "Use formats like `10m`, `1h`, `2d`. Min 10 seconds, max 30 days."),
                ephemeral=True,
            )
        target = channel or interaction.channel
        if not isinstance(target, discord.TextChannel):
            return await interaction.response.send_message(
                embed=error_embed("Invalid Channel", "Please choose a text channel."),
                ephemeral=True,
            )
        prize = (prize or "").strip()
        if not prize:
            return await interaction.response.send_message(
                embed=error_embed("Prize Required", "Please provide a prize."),
                ephemeral=True,
            )
        if len(prize) > 256:
            return await interaction.response.send_message(
                embed=error_embed("Prize Too Long", "Prize must be 256 characters or fewer."),
                ephemeral=True,
            )

        embed = base_embed(
            "🎉 Giveaway",
            f"**Prize:** {prize}\n"
            f"**Winners:** {winners}\n"
            f"**Ends:** <t:{int(ends_at.timestamp())}:R> (<t:{int(ends_at.timestamp())}:F>)\n"
            f"**Hosted by:** {interaction.user.mention}\n\n"
            "Click **Enter Giveaway** or react 🎉 to enter!\n"
            "Entries made while I'm offline are counted automatically when I'm back online.",
            hero=False,
        )
        embed.set_footer(text="ᴘʀɪᴍᴇ ɢᴇɴᴇʀᴀᴛɪᴏɴ ᴀssɪsᴛᴀɴᴛ • Giveaway")
        await interaction.response.defer(ephemeral=True)
        try:
            msg = await target.send(embed=embed, view=GiveawayView())
        except discord.HTTPException as exc:
            return await interaction.followup.send(
                embed=error_embed("Could Not Post Giveaway", f"I couldn't post the giveaway in {target.mention}. Check my permissions. ({exc})"),
                ephemeral=True,
            )
        try:
            await self.bot.db.execute(
                "INSERT INTO giveaways (guild_id, channel_id, message_id, host_id, prize, winners_count, ends_at, ended, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, 0, ?)",
                (
                    interaction.guild.id,
                    target.id,
                    msg.id,
                    interaction.user.id,
                    prize,
                    winners,
                    ends_at.isoformat(),
                    _utcnow().isoformat(),
                ),
            )
        except Exception:
            log.exception("Failed to save giveaway for message %s", msg.id)
            try:
                await msg.delete()
            except Exception:
                pass
            return await interaction.followup.send(
                embed=error_embed("Could Not Save Giveaway", "I couldn't save that giveaway. Please try again."),
                ephemeral=True,
            )
        try:
            await msg.add_reaction(ENTRY_EMOJI)
        except discord.Forbidden:
            log.warning("Missing Add Reactions permission while creating giveaway in channel %s.", target.id)
        except Exception:
            log.warning("Could not add entry reaction while creating giveaway in channel %s.", target.id, exc_info=True)
        await interaction.followup.send(
            embed=success_embed(
                "Giveaway Created",
                f"Giveaway posted in {target.mention}.\n\nMembers can click the button **or react 🎉** — reactions count even if I go offline and are synced when I'm back.",
            ),
            ephemeral=True,
        )
        await send_log(
            self.bot,
            interaction.guild,
            "server",
            base_embed(
                "🎉 Giveaway Created",
                f"Prize: **{prize}**\nChannel: {target.mention}\nHost: {interaction.user.mention}",
            ),
        )

    @giveaway.command(name="end", description="End a giveaway early by message ID.")
    @app_commands.describe(message_id="Giveaway message ID")
    @guild_only()
    @is_admin()
    @app_commands.checks.cooldown(3, 10.0, key=lambda i: (i.guild_id, i.user.id))
    async def end(self, interaction: discord.Interaction, message_id: str):
        try:
            mid = int(message_id)
        except ValueError:
            return await interaction.response.send_message(
                embed=error_embed("Invalid ID", "Provide a valid message ID."),
                ephemeral=True,
            )
        row = await self.bot.db.fetchone(
            "SELECT * FROM giveaways WHERE guild_id = ? AND message_id = ?",
            (interaction.guild_id, mid),
        )
        if not row:
            return await interaction.response.send_message(
                embed=error_embed("Not Found", "No giveaway found with that message ID."),
                ephemeral=True,
            )
        if int(row["ended"]) == 1:
            return await interaction.response.send_message(
                embed=warning_embed("Already Ended", "That giveaway has already ended."),
                ephemeral=True,
            )
        await interaction.response.defer(ephemeral=True, thinking=True)
        giveaway_id = int(row["id"])
        # Make the manual end durable: moving the deadline to now ensures the
        # maintenance loop retries if Discord is unreachable on this attempt
        # (and finishes the end after a restart if the bot crashes here).
        await self.bot.db.execute(
            "UPDATE giveaways SET ends_at = ? WHERE id = ? AND ended = 0",
            (_utcnow().isoformat(), giveaway_id),
        )
        try:
            outcome = await self.end_giveaway_by_id(giveaway_id, trigger="manual")
        except GiveawayTransientError as exc:
            log.warning("Manual giveaway end deferred for %s: %s", giveaway_id, exc)
            await interaction.followup.send(
                embed=error_embed(
                    "Discord API Unavailable",
                    "I couldn't reach Discord right now. I'll retry ending the giveaway automatically.",
                ),
                ephemeral=True,
            )
            return
        if outcome is None or not outcome.ended:
            await interaction.followup.send(
                embed=error_embed("Could Not End", "I couldn't end that giveaway right now. I'll retry automatically."),
                ephemeral=True,
            )
            return
        winners_text = ", ".join(f"<@{w}>" for w in outcome.winners) if outcome.winners else "No valid entries."
        await interaction.followup.send(
            embed=success_embed(
                "Giveaway Ended",
                f"Counted **{outcome.added}** new entries from reactions (total **{outcome.total}**).\nWinner(s): {winners_text}",
            ),
            ephemeral=True,
        )

    @giveaway.command(name="sync", description="Recount reactions and recover giveaway entries made while I was offline.")
    @app_commands.describe(message_id="Giveaway message ID")
    @guild_only()
    @is_admin()
    @app_commands.checks.cooldown(3, 10.0, key=lambda i: (i.guild_id, i.user.id))
    async def sync_giveaway(self, interaction: discord.Interaction, message_id: str):
        try:
            mid = int(message_id)
        except ValueError:
            return await interaction.response.send_message(
                embed=error_embed("Invalid ID", "Provide a valid message ID."),
                ephemeral=True,
            )
        row = await self.bot.db.fetchone(
            "SELECT * FROM giveaways WHERE guild_id = ? AND message_id = ?",
            (interaction.guild_id, mid),
        )
        if not row:
            return await interaction.response.send_message(
                embed=error_embed("Not Found", "No giveaway found with that message ID."),
                ephemeral=True,
            )
        await interaction.response.defer(ephemeral=True, thinking=True)
        giveaway_id = int(row["id"])
        try:
            row = await self.bot.db.fetchone("SELECT * FROM giveaways WHERE id = ?", (giveaway_id,))
            if not row:
                await interaction.followup.send(
                    embed=error_embed("Not Found", "This giveaway no longer exists."),
                    ephemeral=True,
                )
                return
            if int(row["ended"]) == 1:
                await interaction.followup.send(
                    embed=warning_embed("Already Ended", "That giveaway has already ended."),
                    ephemeral=True,
                )
                return
            ends_at = _parse_iso(_row_get(row, "ends_at"))
            if ends_at is not None and ends_at <= _utcnow():
                outcome = await self.end_giveaway_by_id(giveaway_id, trigger="manual-sync")
                if outcome is None or not outcome.ended:
                    embed = error_embed("Could Not End", "I couldn't finish that giveaway right now. I'll retry automatically.")
                else:
                    winners_text = ", ".join(f"<@{w}>" for w in outcome.winners) if outcome.winners else "No valid entries."
                    embed = success_embed(
                        "Giveaway Synced & Ended",
                        f"Recovered **{outcome.added}** new entries before drawing (total **{outcome.total}**).\nWinners: {winners_text}",
                    )
            else:
                outcome = await self.reconcile_giveaway(giveaway_id, reason="manual")
                if outcome is None:
                    embed = error_embed("Not Found", "This giveaway no longer exists.")
                elif not outcome.message_found:
                    embed = warning_embed(
                        "Message Unavailable",
                        "I couldn't read the giveaway message. Stored entries are safe and I'll keep trying.",
                    )
                else:
                    noun = "entry" if outcome.added == 1 else "entries"
                    embed = success_embed(
                        "Giveaway Synced",
                        f"Recovered **{outcome.added}** new {noun} from reactions.\nTotal entries: **{outcome.total}**.",
                    )
        except GiveawayTransientError as exc:
            log.warning("Manual giveaway sync failed for %s: %s", giveaway_id, exc)
            embed = error_embed("Discord API Unavailable", "I couldn't reach Discord right now. Please try again in a moment.")
        await interaction.followup.send(embed=embed, ephemeral=True)

    @giveaway.command(name="reroll", description="Reroll a winner for an ended giveaway.")
    @app_commands.describe(message_id="Giveaway message ID")
    @guild_only()
    @is_admin()
    @app_commands.checks.cooldown(3, 10.0, key=lambda i: (i.guild_id, i.user.id))
    async def reroll(self, interaction: discord.Interaction, message_id: str):
        try:
            mid = int(message_id)
        except ValueError:
            return await interaction.response.send_message(
                embed=error_embed("Invalid ID", "Provide a valid message ID."),
                ephemeral=True,
            )
        row = await self.bot.db.fetchone(
            "SELECT * FROM giveaways WHERE guild_id = ? AND message_id = ?",
            (interaction.guild_id, mid),
        )
        if not row:
            return await interaction.response.send_message(
                embed=error_embed("Not Found", "No giveaway found with that message ID."),
                ephemeral=True,
            )
        if int(row["ended"]) != 1:
            return await interaction.response.send_message(
                embed=warning_embed("Giveaway Still Active", "End the giveaway first, then reroll a winner."),
                ephemeral=True,
            )
        await interaction.response.defer(ephemeral=True, thinking=True)
        giveaway_id = int(row["id"])
        embed: discord.Embed
        try:
            async with self._lock_for(giveaway_id):
                row = await self.bot.db.fetchone("SELECT * FROM giveaways WHERE id = ?", (giveaway_id,))
                if not row:
                    embed = error_embed("Not Found", "This giveaway no longer exists.")
                elif int(row["ended"]) != 1:
                    embed = warning_embed("Giveaway Still Active", "End the giveaway first, then reroll a winner.")
                else:
                    previous = set(_parse_winner_ids(row))
                    winners = await self._pick_winners(
                        giveaway_id, max(1, int(row["winners_count"] or 1)), exclude=previous
                    )
                    if not winners:
                        if previous:
                            embed = warning_embed("No Eligible Entries", "There are no other entries to reroll (previous winners are excluded).")
                        else:
                            embed = warning_embed("No Entries", "There are no entries to reroll.")
                    else:
                        total = await self._entry_count(giveaway_id)
                        await self.bot.db.execute(
                            "UPDATE giveaways SET winner_ids = ? WHERE id = ? AND ended = 1",
                            (json.dumps(winners), giveaway_id),
                        )
                        guild = self.bot.get_guild(int(row["guild_id"]))
                        if guild is None and isinstance(interaction.guild, discord.Guild):
                            guild = interaction.guild
                        channel = guild.get_channel(int(row["channel_id"])) if guild is not None else None
                        if channel is not None and hasattr(channel, "fetch_message"):
                            try:
                                msg = await channel.fetch_message(int(row["message_id"]))
                                if msg is not None:
                                    await msg.edit(embed=self._ended_embed(row, winners, total), view=None)
                            except Exception:
                                log.warning("Could not update giveaway message on reroll for %s", giveaway_id)
                        mentions = ", ".join(f"<@{w}>" for w in winners)
                        if channel is not None and hasattr(channel, "send"):
                            try:
                                await channel.send(
                                    f"🎉 **Reroll winner{'s' if len(winners) > 1 else ''}:** {mentions} for **{row['prize']}**! ({total} entries)"
                                )
                            except Exception:
                                log.warning("Could not announce giveaway reroll for %s", giveaway_id)
                        embed = success_embed(
                            "Reroll Winners" if len(winners) > 1 else "Reroll Winner",
                            f"New winner{'s' if len(winners) > 1 else ''}: {mentions} for **{row['prize']}**!",
                        )
        except Exception:
            log.exception("Giveaway reroll failed for %s", giveaway_id)
            embed = error_embed("Reroll Failed", "Something went wrong while rerolling. Check my permissions and try again.")
        await interaction.followup.send(embed=embed, ephemeral=True)

    @giveaway.command(name="cancel", description="Cancel a giveaway and delete its record.")
    @app_commands.describe(message_id="Giveaway message ID")
    @guild_only()
    @is_admin()
    @app_commands.checks.cooldown(3, 10.0, key=lambda i: (i.guild_id, i.user.id))
    async def cancel(self, interaction: discord.Interaction, message_id: str):
        try:
            mid = int(message_id)
        except ValueError:
            return await interaction.response.send_message(
                embed=error_embed("Invalid ID", "Provide a valid message ID."),
                ephemeral=True,
            )
        row = await self.bot.db.fetchone(
            "SELECT * FROM giveaways WHERE guild_id = ? AND message_id = ?",
            (interaction.guild_id, mid),
        )
        if not row:
            return await interaction.response.send_message(
                embed=error_embed("Not Found", "No giveaway found with that message ID."),
                ephemeral=True,
            )
        giveaway_id = int(row["id"])
        channel = interaction.guild.get_channel(int(row["channel_id"])) if interaction.guild else None
        if channel is not None and hasattr(channel, "fetch_message"):
            try:
                msg = await channel.fetch_message(mid)
                await msg.edit(
                    embed=base_embed(
                        "🎉 Giveaway Cancelled",
                        f"Prize: **{row['prize']}**\nThis giveaway was cancelled.",
                    ),
                    view=None,
                )
            except discord.NotFound:
                pass
            except Exception:
                log.warning("Could not update cancelled giveaway message %s", mid, exc_info=True)
                return await interaction.response.send_message(
                    embed=error_embed("Could Not Cancel", "I couldn't update the giveaway message right now. Please try again."),
                    ephemeral=True,
                )
        async with self._lock_for(giveaway_id):
            async with self.bot.db.transaction() as tx:
                await tx.execute("DELETE FROM giveaway_entries WHERE giveaway_id = ?", (giveaway_id,))
                await tx.execute("DELETE FROM giveaways WHERE id = ?", (giveaway_id,))
            self._clear_retry(giveaway_id)
        await interaction.response.send_message(
            embed=success_embed("Giveaway Cancelled", "The giveaway has been cancelled."),
            ephemeral=True,
        )

    @giveaway.command(name="list", description="List active giveaways in this server.")
    @guild_only()
    @is_admin()
    @app_commands.checks.cooldown(3, 10.0, key=lambda i: (i.guild_id, i.user.id))
    async def list_giveaways(self, interaction: discord.Interaction):
        rows = await self.bot.db.fetchall(
            "SELECT g.*, (SELECT COUNT(*) FROM giveaway_entries e WHERE e.giveaway_id = g.id) AS entries_count "
            "FROM giveaways g WHERE g.guild_id = ? AND g.ended = 0 ORDER BY g.ends_at ASC",
            (interaction.guild_id,),
        )
        if not rows:
            return await interaction.response.send_message(
                embed=info_embed("Active Giveaways", "No active giveaways."),
                ephemeral=True,
            )
        lines = []
        for r in rows[:20]:
            ends_at = _parse_iso(_row_get(r, "ends_at"))
            timestamp = int(ends_at.timestamp()) if ends_at is not None else 0
            lines.append(
                f"• **{r['prize']}** — msg `{r['message_id']}` — "
                f"**{int(r['entries_count'] or 0)}** entries — ends <t:{timestamp}:R>"
            )
        if len(rows) > 20:
            lines.append(f"\n…and **{len(rows) - 20}** more.")
        await interaction.response.send_message(
            embed=info_embed("Active Giveaways", "\n".join(lines)),
            ephemeral=True,
        )


async def setup(bot: commands.Bot):
    await bot.add_cog(Giveaways(bot))
