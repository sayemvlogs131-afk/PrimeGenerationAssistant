from __future__ import annotations

import asyncio
import json
import logging
import time
from pathlib import Path
from typing import Any

import discord
from discord import app_commands
from discord.ext import commands

from config import ALLOWED_GUILD_ID, settings
from utils.checks import guild_only
from utils.embeds import error_embed, info_embed, success_embed, warning_embed

log = logging.getLogger("prime-bot")

STATE_PATH = Path(__file__).resolve().parents[1] / "data" / "voice_state.json"
VOICE_TYPES = (discord.VoiceChannel, discord.StageChannel)


class VoiceError(RuntimeError):
    """User-facing voice connection error."""


async def voice_access(interaction: discord.Interaction) -> bool:
    """Only the owner/administrators may control where the bot sits."""
    if settings.owner_id and interaction.user.id == settings.owner_id:
        return True
    app = interaction.client.application
    if app and app.owner and interaction.user.id == app.owner.id:
        return True
    if isinstance(interaction.user, discord.Member) and interaction.user.guild_permissions.administrator:
        return True
    raise app_commands.CheckFailure("Only the bot owner or a server administrator can use voice commands.")


class Voice(commands.Cog):
    """Persistent voice presence: join once and stay connected until this PC shuts down.

    Resilience layers:
    * every gateway READY (initial start or a brand-new session after an outage) re-restores
      the saved channel;
    * a background watchdog checks every 10s and reconnects after silent drops, sleep/wake
      or failed rejoin attempts, retrying forever with capped exponential backoff;
    * ``on_voice_state_update`` reacts quickly to kicks/disconnects and tracks moderator moves;
    * stale discord.py voice clients (e.g. left over after an invalidated gateway session)
      are forcibly cleaned up before every reconnect attempt.
    """

    WATCHDOG_INTERVAL = 10.0
    RESTORE_DELAY = 3.0
    REJOIN_DELAY = 4.0
    DISCONNECT_GRACE = 20.0
    BACKOFF_START = 15.0
    BACKOFF_MAX = 60.0
    CONNECT_TIMEOUT = 30.0
    DISCONNECT_TIMEOUT = 12.0

    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self._lock = asyncio.Lock()
        self._shutting_down = False
        self._watchdog_task: asyncio.Task[Any] | None = None
        self._reconcile_tasks: dict[int, asyncio.Task[Any]] = {}
        self._disconnected_since: dict[int, float] = {}
        self._next_attempt: dict[int, float] = {}
        self._failures: dict[int, int] = {}
        self._last_error: dict[int, str] = {}
        self.state: dict[str, dict[str, int]] = self._load_state()

    # ---------- cog lifecycle ----------

    async def cog_load(self) -> None:
        self._watchdog_task = asyncio.create_task(self._watchdog_loop(), name="voice-watchdog")

    async def cog_unload(self) -> None:
        self._shutting_down = True
        if self._watchdog_task is not None:
            self._watchdog_task.cancel()
            self._watchdog_task = None
        tasks = list(self._reconcile_tasks.values())
        self._reconcile_tasks.clear()
        for task in tasks:
            if not task.done():
                task.cancel()

    # ---------- persistent state ----------

    def _load_state(self) -> dict[str, dict[str, int]]:
        try:
            raw = json.loads(STATE_PATH.read_text(encoding="utf-8"))
        except (OSError, ValueError, TypeError):
            return {}
        loaded: dict[str, dict[str, int]] = {}
        if not isinstance(raw, dict):
            return loaded
        for key, value in raw.items():
            if not isinstance(value, dict) or "channel_id" not in value:
                continue
            try:
                loaded[str(int(key))] = {
                    "channel_id": int(value["channel_id"]),
                    "user_id": max(int(value.get("user_id") or 0), 0),
                }
            except (TypeError, ValueError):
                continue
        return loaded

    def _save_state(self) -> None:
        try:
            STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
            temp = STATE_PATH.with_name(STATE_PATH.name + ".tmp")
            temp.write_text(json.dumps(self.state, indent=2), encoding="utf-8")
            temp.replace(STATE_PATH)
        except OSError:
            log.exception("Failed to save voice state")

    @staticmethod
    def _parse_saved(info: Any) -> tuple[int, int]:
        if not isinstance(info, dict):
            return 0, 0
        try:
            channel_id = int(info.get("channel_id") or 0)
            user_id = int(info.get("user_id") or 0)
        except (TypeError, ValueError):
            return 0, 0
        return max(channel_id, 0), max(user_id, 0)

    def _remember(self, guild_id: int, channel_id: int, requester_id: int | None) -> None:
        key = str(guild_id)
        previous = self.state.get(key, {})
        user_id = max(int(requester_id or previous.get("user_id") or 0), 0)
        updated = {"channel_id": int(channel_id), "user_id": user_id}
        if previous == updated:
            return
        self.state[key] = updated
        self._save_state()

    def _forget(self, guild_id: int) -> None:
        task = self._reconcile_tasks.pop(guild_id, None)
        if task is not None and not task.done() and task is not asyncio.current_task():
            task.cancel()
        removed = self.state.pop(str(guild_id), None) is not None
        self._reset_failures(guild_id)
        self._last_error.pop(guild_id, None)
        if removed:
            self._save_state()

    # ---------- failure tracking / backoff ----------

    def _reset_failures(self, guild_id: int) -> None:
        self._disconnected_since.pop(guild_id, None)
        self._next_attempt.pop(guild_id, None)
        self._failures.pop(guild_id, None)

    def _note_failure(self, guild_id: int, message: str) -> None:
        attempts = self._failures.get(guild_id, 0) + 1
        self._failures[guild_id] = attempts
        delay = min(self.BACKOFF_MAX, self.BACKOFF_START * (2 ** min(attempts - 1, 4)))
        now = time.monotonic()
        self._next_attempt[guild_id] = now + delay
        self._disconnected_since[guild_id] = now
        self._last_error[guild_id] = message[:400]
        log.warning(
            "Voice reconnect backoff for guild %s: next attempt in %.0fs (failure #%d)",
            guild_id,
            delay,
            attempts,
        )

    # ---------- gateway / connection helpers ----------

    def _gateway_alive(self) -> bool:
        if self._shutting_down or self.bot.is_closed() or not self.bot.is_ready():
            return False
        ws = getattr(self.bot, "ws", None)
        if ws is None or not getattr(ws, "open", False):
            return False
        # A fresh websocket has session_id=None until its READY is processed.
        if hasattr(ws, "session_id") and not getattr(ws, "session_id", None):
            return False
        return True

    @staticmethod
    def _voice_healthy(voice: Any, channel_id: int | None = None) -> bool:
        """Check that a VoiceClient is not only flagged connected but still alive."""
        if voice is None:
            return False
        try:
            if not voice.is_connected():
                return False
        except Exception:
            return False
        if channel_id is not None:
            channel = getattr(voice, "channel", None)
            if channel is None or getattr(channel, "id", None) != channel_id:
                return False
        connection = getattr(voice, "_connection", None)
        if connection is None:
            return True
        runner = getattr(connection, "_runner", None)
        if runner is not None and callable(getattr(runner, "done", None)) and runner.done():
            # The websocket poller task died (e.g. after a network drop) while
            # the connection state was left as connected: this is a zombie.
            return False
        ws = getattr(connection, "ws", None)
        if ws is not None:
            raw = getattr(ws, "ws", None)
            if raw is not None and bool(getattr(raw, "closed", False)):
                return False
        return True

    @classmethod
    def _is_home(cls, guild: discord.Guild, channel_id: int) -> bool:
        return cls._voice_healthy(guild.voice_client, channel_id)

    def _check_channel_access(
        self,
        guild: discord.Guild,
        channel: discord.VoiceChannel | discord.StageChannel,
    ) -> None:
        me = guild.me
        if me is None:
            return
        perms = channel.permissions_for(me)
        missing: list[str] = []
        if not perms.view_channel:
            missing.append("View Channel")
        if not perms.connect:
            missing.append("Connect")
        if missing:
            raise VoiceError(
                f"I don't have permission to join {channel.mention}. Missing: **{', '.join(missing)}**."
            )
        limit = getattr(channel, "user_limit", 0) or 0
        if limit and not perms.administrator:
            members = getattr(channel, "members", [])
            if len(members) >= limit and me not in members:
                raise VoiceError(f"{channel.mention} is full right now ({len(members)}/{limit}). I'll retry automatically.")

    async def _hard_cleanup_voice_client(self, guild: discord.Guild, voice: Any) -> None:
        """Remove a stale/half-connected voice client without waiting on the gateway."""
        try:
            voice.stop()
        except Exception:
            pass
        connection = getattr(voice, "_connection", None)
        tasks: list[asyncio.Task[Any]] = []
        if connection is not None:
            for attr in ("_connector", "_runner"):
                task = getattr(connection, attr, None)
                if isinstance(task, asyncio.Task):
                    if not task.done():
                        task.cancel()
                        tasks.append(task)
                    try:
                        setattr(connection, attr, None)
                    except Exception:
                        pass
            soft = getattr(connection, "soft_disconnect", None)
            if soft is not None:
                try:
                    await asyncio.wait_for(soft(), timeout=5.0)
                except Exception:
                    pass
            if tasks:
                try:
                    await asyncio.wait_for(
                        asyncio.gather(*tasks, return_exceptions=True),
                        timeout=3.0,
                    )
                except Exception:
                    pass
            reader = getattr(connection, "_socket_reader", None)
            stop_reader = getattr(reader, "stop", None)
            if stop_reader is not None:
                try:
                    stop_reader()
                except Exception:
                    pass
        cleanup = getattr(voice, "cleanup", None)
        if cleanup is not None:
            try:
                cleanup()
            except Exception:
                pass
        if guild.voice_client is voice:
            # Last resort: purge the guild mapping so connect() can create a new client.
            state = getattr(self.bot, "_connection", None)
            remover = getattr(state, "_remove_voice_client", None)
            if callable(remover):
                try:
                    remover(guild.id)
                except Exception:
                    pass
        if guild.voice_client is voice:
            log.warning("Stale voice client could not be removed from the guild cache.")

    async def _drop_voice_client(self, guild: discord.Guild, voice: Any) -> None:
        if voice is None:
            return
        if voice.channel is not None and self._voice_healthy(voice):
            try:
                await asyncio.wait_for(voice.disconnect(force=True), timeout=self.DISCONNECT_TIMEOUT)
            except Exception:
                log.warning("Voice disconnect timed out or failed; forcing cleanup.", exc_info=True)
            else:
                if guild.voice_client is not voice:
                    return
        await self._hard_cleanup_voice_client(guild, voice)

    async def _connect_locked(
        self,
        guild: discord.Guild,
        channel: discord.VoiceChannel | discord.StageChannel,
        requester_id: int | None,
        *,
        reason: str,
    ) -> discord.VoiceProtocol:
        if ALLOWED_GUILD_ID and guild.id != ALLOWED_GUILD_ID:
            raise VoiceError("Voice is limited to the configured server.")
        self._check_channel_access(guild, channel)
        existing = guild.voice_client
        if existing is not None:
            await self._drop_voice_client(guild, existing)
        try:
            voice = await channel.connect(reconnect=True, timeout=self.CONNECT_TIMEOUT)
        except asyncio.TimeoutError as exc:
            raise VoiceError("Discord did not answer the voice handshake in time. I'll try again automatically.") from exc
        except discord.ClientException as exc:
            raise VoiceError(f"Discord refused the voice connection: {exc}") from exc
        self._remember(guild.id, channel.id, requester_id)
        return voice

    # ---------- reconciliation ----------

    async def _reconcile(self, guild_id: int, *, reason: str) -> bool:
        """Make the live voice connection match the saved state for one guild."""
        if not self._gateway_alive():
            return False
        bot = self.bot
        key = str(guild_id)
        guild = bot.get_guild(guild_id)
        if guild is None or key not in self.state:
            return False
        channel_id, _ = self._parse_saved(self.state.get(key))
        if not channel_id:
            self._forget(guild_id)
            return False
        channel = guild.get_channel(channel_id)
        if not isinstance(channel, VOICE_TYPES):
            log.warning("Saved voice channel %s is gone; clearing saved voice state for %s.", channel_id, guild.name)
            self._forget(guild_id)
            return False
        if self._is_home(guild, channel_id):
            self._reset_failures(guild_id)
            return True

        async with self._lock:
            if not self._gateway_alive():
                return False
            guild = bot.get_guild(guild_id)
            if guild is None:
                return False
            info = self.state.get(key)
            if not info:
                return False
            channel_id, requester_id = self._parse_saved(info)
            if not channel_id:
                self._forget(guild_id)
                return False
            channel = guild.get_channel(channel_id)
            if not isinstance(channel, VOICE_TYPES):
                log.warning("Saved voice channel %s is gone; clearing saved voice state for %s.", channel_id, guild.name)
                self._forget(guild_id)
                return False
            if self._is_home(guild, channel_id):
                self._reset_failures(guild_id)
                return True
            try:
                await self._connect_locked(guild, channel, requester_id or None, reason=reason)
            except asyncio.CancelledError:
                raise
            except VoiceError as exc:
                self._note_failure(guild_id, str(exc))
                log.warning("Voice %s failed for %s: %s", reason, channel.name, exc)
                return False
            except Exception as exc:
                self._note_failure(guild_id, f"{type(exc).__name__}: {exc}")
                log.warning("Voice %s failed for %s", reason, channel.name, exc_info=True)
                return False
            self._reset_failures(guild_id)
            self._last_error.pop(guild_id, None)
            log.info("Voice %s complete: %s → %s", reason, guild.name, channel.name)
            return True

    def _schedule_reconcile(self, guild_id: int, delay: float = 0.0, *, reason: str = "reconcile") -> None:
        if self._shutting_down:
            return
        pending = self._reconcile_tasks.get(guild_id)
        if pending is not None and not pending.done():
            return

        async def runner() -> None:
            try:
                if delay > 0:
                    await asyncio.sleep(delay)
                await self._reconcile(guild_id, reason=reason)
            except asyncio.CancelledError:
                raise
            except Exception:
                log.exception("Voice reconcile task crashed for guild %s", guild_id)
            finally:
                if self._reconcile_tasks.get(guild_id) is asyncio.current_task():
                    self._reconcile_tasks.pop(guild_id, None)

        self._reconcile_tasks[guild_id] = asyncio.create_task(runner(), name=f"voice-reconcile-{guild_id}")

    def _reschedule_reconcile(self, guild_id: int, delay: float, *, reason: str) -> None:
        if self._shutting_down:
            return
        pending = self._reconcile_tasks.pop(guild_id, None)
        if pending is not None and not pending.done() and pending is not asyncio.current_task():
            pending.cancel()
        self._schedule_reconcile(guild_id, delay, reason=reason)

    def _check_health(self, guild: discord.Guild) -> bool:
        """Return True when the watchdog should trigger a reconcile attempt."""
        info = self.state.get(str(guild.id))
        if not info:
            return False
        channel_id, _ = self._parse_saved(info)
        if not channel_id:
            return True  # reconcile clears malformed state
        channel = guild.get_channel(channel_id)
        if not isinstance(channel, VOICE_TYPES):
            return True  # reconcile clears stale state
        if self._is_home(guild, channel_id):
            self._reset_failures(guild.id)
            return False
        now = time.monotonic()
        since = self._disconnected_since.setdefault(guild.id, now)
        if now - since < self.DISCONNECT_GRACE:
            return False
        if now < self._next_attempt.get(guild.id, 0.0):
            return False
        return True

    async def _watchdog_loop(self) -> None:
        try:
            await asyncio.sleep(self.WATCHDOG_INTERVAL)
            while not self._shutting_down:
                try:
                    if self._gateway_alive():
                        for key in list(self.state):
                            try:
                                guild_id = int(key)
                            except (TypeError, ValueError):
                                continue
                            guild = self.bot.get_guild(guild_id)
                            if guild is None:
                                continue
                            if self._check_health(guild):
                                self._schedule_reconcile(guild_id, 0.0, reason="watchdog")
                except asyncio.CancelledError:
                    raise
                except Exception:
                    log.exception("Voice watchdog iteration failed")
                await asyncio.sleep(self.WATCHDOG_INTERVAL)
        except asyncio.CancelledError:
            return

    # ---------- gateway events ----------

    @commands.Cog.listener()
    async def on_ready(self) -> None:
        # Fires on the first READY and again after every fresh gateway session,
        # so a voice connection lost during an outage is always restored.
        if self._shutting_down:
            return
        for key in list(self.state):
            try:
                guild_id = int(key)
            except (TypeError, ValueError):
                self.state.pop(key, None)
                continue
            self._reset_failures(guild_id)
            self._reschedule_reconcile(guild_id, self.RESTORE_DELAY, reason="restore")

    @commands.Cog.listener()
    async def on_resumed(self) -> None:
        if self._shutting_down:
            return
        for key in list(self.state):
            try:
                guild_id = int(key)
            except (TypeError, ValueError):
                continue
            self._reschedule_reconcile(guild_id, 2.0, reason="resume-check")

    @commands.Cog.listener()
    async def on_guild_channel_delete(self, channel: discord.abc.GuildChannel) -> None:
        if not isinstance(channel, VOICE_TYPES):
            return
        guild = channel.guild
        info = self.state.get(str(guild.id))
        if not info:
            return
        channel_id, _ = self._parse_saved(info)
        if channel_id == channel.id:
            log.warning("Saved voice channel %s was deleted; clearing saved voice state.", channel.id)
            self._forget(guild.id)

    @commands.Cog.listener()
    async def on_voice_state_update(
        self,
        member: discord.Member,
        before: discord.VoiceState,
        after: discord.VoiceState,
    ) -> None:
        if self._shutting_down or self.bot.user is None or member.id != self.bot.user.id:
            return
        guild = member.guild
        guild_id = guild.id
        info = self.state.get(str(guild_id))
        if not info:
            return
        if after.channel is not None:
            if before.channel is None or before.channel.id != after.channel.id:
                saved_id, user_id = self._parse_saved(info)
                if after.channel.id != saved_id:
                    log.info("Bot was moved to voice channel %s; saving it as the new home.", after.channel.name)
                    self._remember(guild_id, after.channel.id, user_id or None)
                self._reset_failures(guild_id)
            return
        if before.channel is None:
            return
        # The bot was disconnected from voice while a saved channel still exists.
        self._disconnected_since.setdefault(guild_id, time.monotonic())
        if self._lock.locked():
            # Our own connect/switch is in flight; the running reconcile verifies the result.
            return
        self._schedule_reconcile(guild_id, delay=self.REJOIN_DELAY, reason="rejoin")

    # ---------- commands ----------

    @app_commands.command(name="join", description="Join your voice channel and stay connected until this PC shuts down.")
    @guild_only()
    @app_commands.check(voice_access)
    @app_commands.checks.cooldown(3, 10.0, key=lambda i: (i.guild_id, i.user.id))
    async def join(self, interaction: discord.Interaction) -> None:
        member = interaction.user
        guild = interaction.guild
        if not isinstance(member, discord.Member) or guild is None or member.voice is None or member.voice.channel is None:
            await interaction.response.send_message(
                embed=warning_embed(
                    "Join a Voice Channel First",
                    "Connect to a voice channel in this server, then run `/join` again.",
                ),
                ephemeral=True,
            )
            return

        await interaction.response.defer(ephemeral=True, thinking=True)
        joined_channel: discord.VoiceChannel | discord.StageChannel | None = None
        already_there = False
        async with self._lock:
            if self._shutting_down:
                await interaction.followup.send(
                    embed=warning_embed("Bot Restarting", "The bot is shutting down. Try `/join` again in a moment."),
                    ephemeral=True,
                )
                return
            current = member.voice.channel if member.voice is not None else None
            if not isinstance(current, VOICE_TYPES):
                await interaction.followup.send(
                    embed=warning_embed(
                        "Join a Voice Channel First",
                        "You are no longer in a voice channel. Join one and run `/join` again.",
                    ),
                    ephemeral=True,
                )
                return
            voice = guild.voice_client
            if self._voice_healthy(voice, current.id):
                self._remember(guild.id, current.id, member.id)
                self._reset_failures(guild.id)
                self._last_error.pop(guild.id, None)
                joined_channel = current
                already_there = True
            else:
                try:
                    await self._connect_locked(guild, current, member.id, reason="join")
                except VoiceError as exc:
                    await interaction.followup.send(embed=error_embed("Could Not Join", str(exc)), ephemeral=True)
                    return
                except Exception as exc:
                    log.exception("Voice join failed")
                    await interaction.followup.send(
                        embed=error_embed("Could Not Join", f"I couldn't connect to **{current.name}**: {exc}"),
                        ephemeral=True,
                    )
                    return
                self._reset_failures(guild.id)
                self._last_error.pop(guild.id, None)
                joined_channel = current

        assert joined_channel is not None
        if already_there:
            embed = success_embed("Already Connected", f"I'm already connected to **{joined_channel.name}**.")
        else:
            embed = success_embed(
                "Joined Voice Channel",
                f"Connected to **{joined_channel.name}**.\n\n"
                "I will stay here until this PC shuts down, and I'll rejoin automatically after disconnects or restarts.",
            )
        embed.add_field(name="🔒 Stays connected", value="No idle timeout — no one needs to re-invite me.", inline=False)
        embed.add_field(name="♻️ Auto-rejoin", value=f"Enabled (watchdog checks every {int(self.WATCHDOG_INTERVAL)}s).", inline=False)
        await interaction.followup.send(embed=embed, ephemeral=True)

    @app_commands.command(name="leave", description="Disconnect the bot from voice and disable automatic rejoin.")
    @guild_only()
    @app_commands.check(voice_access)
    @app_commands.checks.cooldown(3, 10.0, key=lambda i: (i.guild_id, i.user.id))
    async def leave(self, interaction: discord.Interaction) -> None:
        guild = interaction.guild
        assert guild is not None
        await interaction.response.defer(ephemeral=True, thinking=True)
        # Remove the saved state FIRST so events/watchdog never try to rejoin.
        had_state = str(guild.id) in self.state
        self._forget(guild.id)
        name = "voice"
        voice = None
        async with self._lock:
            # Clear again inside the lock in case a reconcile finished right as we waited for it.
            self._forget(guild.id)
            voice = guild.voice_client
            if voice is not None:
                if voice.channel is not None:
                    name = voice.channel.name
                await self._drop_voice_client(guild, voice)
        if voice is None and not had_state:
            description = "The bot is not connected to voice. Automatic rejoin is already disabled."
        else:
            description = (
                f"Disconnected from **{name}**. Automatic rejoin is disabled.\n\nUse `/join` to enable persistent voice again."
            )
        await interaction.followup.send(
            embed=success_embed("Left Voice", description),
            ephemeral=True,
        )

    @app_commands.command(name="voice-status", description="Show the saved voice channel, connection health and auto-rejoin state.")
    @guild_only()
    @app_commands.check(voice_access)
    @app_commands.checks.cooldown(3, 10.0, key=lambda i: (i.guild_id, i.user.id))
    async def voice_status(self, interaction: discord.Interaction) -> None:
        guild = interaction.guild
        assert guild is not None
        info = self.state.get(str(guild.id))
        channel_id, _ = self._parse_saved(info)
        saved_channel = guild.get_channel(channel_id) if channel_id else None
        voice = guild.voice_client
        connected = self._voice_healthy(voice)
        current_channel = voice.channel if connected and voice.channel is not None else None

        if info is None:
            embed = info_embed(
                "Voice Status",
                "Persistent voice presence is **off**.\n\nJoin a voice channel and run `/join` to enable it.",
            )
            embed.add_field(name="📶 Connected", value=f"Yes — {current_channel.mention}" if connected else "No", inline=True)
            embed.add_field(name="♻️ Auto-Rejoin", value="Disabled", inline=True)
            await interaction.response.send_message(embed=embed, ephemeral=True)
            return

        healthy = bool(channel_id and self._voice_healthy(voice, channel_id))
        if healthy:
            embed = success_embed("Voice Status", "Persistent voice presence is active and healthy.")
        else:
            embed = warning_embed(
                "Voice Status",
                "Persistent voice presence is enabled; I'm reconnecting automatically.",
            )
        saved_value = saved_channel.mention if isinstance(saved_channel, VOICE_TYPES) else f"Missing/deleted (`{channel_id}`)"
        embed.add_field(name="🔊 Saved Channel", value=saved_value, inline=True)
        embed.add_field(name="📶 Connected", value="Yes" if connected else "No", inline=True)
        embed.add_field(name="♻️ Auto-Rejoin", value="Enabled", inline=True)
        if current_channel is not None:
            embed.add_field(name="📍 Current Channel", value=current_channel.mention, inline=True)
        if voice is not None and connected:
            try:
                latency = voice.latency
                if latency == latency and latency != float("inf"):
                    embed.add_field(name="🛰️ Voice Ping", value=f"{latency * 1000:.0f} ms", inline=True)
            except Exception:
                pass
        embed.add_field(name="🛡️ Watchdog", value=f"Active (checks every {int(self.WATCHDOG_INTERVAL)}s)", inline=True)
        attempts = self._failures.get(guild.id, 0)
        if attempts and not healthy:
            embed.add_field(name="🔁 Reconnect Attempts", value=str(attempts), inline=True)
        last_error = self._last_error.get(guild.id)
        if last_error and not healthy:
            embed.add_field(name="⚠️ Last Issue", value=last_error[:1000], inline=False)
        await interaction.response.send_message(embed=embed, ephemeral=True)

    @app_commands.command(name="voice-reconnect", description="Force the bot to reconnect to its saved voice channel.")
    @guild_only()
    @app_commands.check(voice_access)
    @app_commands.checks.cooldown(2, 15.0, key=lambda i: (i.guild_id, i.user.id))
    async def voice_reconnect(self, interaction: discord.Interaction) -> None:
        guild = interaction.guild
        assert guild is not None
        key = str(guild.id)
        if key not in self.state:
            await interaction.response.send_message(
                embed=warning_embed("No Saved Channel", "Persistent voice is off. Join a voice channel and run `/join` first."),
                ephemeral=True,
            )
            return
        await interaction.response.defer(ephemeral=True, thinking=True)
        async with self._lock:
            info = self.state.get(key)
            if not info:
                await interaction.followup.send(
                    embed=warning_embed("No Saved Channel", "Persistent voice was turned off. Use `/join` again."),
                    ephemeral=True,
                )
                return
            channel_id, requester_id = self._parse_saved(info)
            channel = guild.get_channel(channel_id) if channel_id else None
            if not isinstance(channel, VOICE_TYPES):
                self._forget(guild.id)
                await interaction.followup.send(
                    embed=error_embed("Voice Channel Missing", "The saved voice channel no longer exists. Use `/join` again."),
                    ephemeral=True,
                )
                return
            try:
                await self._connect_locked(guild, channel, requester_id or None, reason="manual reconnect")
            except VoiceError as exc:
                self._note_failure(guild.id, str(exc))
                await interaction.followup.send(embed=error_embed("Reconnect Failed", str(exc)), ephemeral=True)
                return
            except Exception as exc:
                self._note_failure(guild.id, f"{type(exc).__name__}: {exc}")
                log.exception("Manual voice reconnect failed")
                await interaction.followup.send(
                    embed=error_embed("Reconnect Failed", f"I couldn't reconnect to **{channel.name}**: {exc}"),
                    ephemeral=True,
                )
                return
            self._reset_failures(guild.id)
            self._last_error.pop(guild.id, None)
        await interaction.followup.send(
            embed=success_embed("Voice Reconnected", f"Reconnected to **{channel.name}**."),
            ephemeral=True,
        )


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(Voice(bot))
