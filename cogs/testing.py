from __future__ import annotations

import importlib.util
import inspect
import json
from typing import Any

import discord
from discord import app_commands
from discord.ext import commands

from config import BRAND_NAME, SERVER_NAME
from utils.checks import guild_only, is_owner
from utils.embeds import (
    base_embed,
    error_embed,
    info_embed,
    success_embed,
    warning_embed,
)
from utils.helpers import format_timedelta

TARGETS = [
    app_commands.Choice(name="All systems", value="all"),
    app_commands.Choice(name="Bot health", value="bot"),
    app_commands.Choice(name="Database", value="database"),
    app_commands.Choice(name="Commands", value="commands"),
    app_commands.Choice(name="Embeds", value="embeds"),
    app_commands.Choice(name="Permissions", value="permissions"),
    app_commands.Choice(name="Voice", value="voice"),
    app_commands.Choice(name="Cogs", value="cogs"),
]

Check = tuple[str, bool, str]


def _line(ok: bool, detail: str) -> str:
    return f"{'✅' if ok else '❌'} {detail}"


class Testing(commands.Cog):
    """Safe, non-destructive self-tests for the bot owner."""

    def __init__(self, bot: commands.Bot):
        self.bot = bot

    # ---------- individual checks ----------

    def _check_bot(self, interaction: discord.Interaction) -> list[Check]:
        bot = self.bot
        uptime = discord.utils.utcnow() - bot.start_time  # type: ignore[operator]
        return [
            ("Logged in", bot.user is not None, str(bot.user) if bot.user else "No user session"),
            ("Gateway", bot.latency >= 0, f"Latency {round(bot.latency * 1000)} ms"),
            ("Guilds", len(bot.guilds) > 0, f"{len(bot.guilds)} server(s) connected"),
            ("Uptime", bool(bot.start_time), f"Online for {format_timedelta(uptime)}"),
        ]

    async def _check_database(self, interaction: discord.Interaction) -> list[Check]:
        bot = self.bot
        backend = str(getattr(bot.db, "backend", "unknown"))
        row = await bot.db.fetchone("SELECT 1 AS ok")
        read_ok = bool(row and row["ok"] == 1)
        assert interaction.guild
        await bot.db.ensure_guild(interaction.guild.id)
        stored = await bot.db.get_guild_settings(interaction.guild.id)
        write_ok = bool(stored and stored["guild_id"] == interaction.guild.id)
        return [
            ("Backend", backend != "unknown", backend),
            ("Read", read_ok, "SELECT 1 returned a row" if read_ok else "No row returned"),
            ("Write", write_ok, "Guild settings saved" if write_ok else "Guild settings missing"),
        ]

    async def _check_commands(self, interaction: discord.Interaction) -> list[Check]:
        app_id = self.bot.application_id
        if not app_id:
            return [("Application ID", False, "No application ID configured")]
        assert interaction.guild
        global_cmds = await self.bot.http.get_global_commands(app_id)
        guild_cmds = await self.bot.http.get_guild_commands(app_id, interaction.guild.id)
        guild_names = [cmd["name"] for cmd in guild_cmds]
        duplicates = sorted({name for name in guild_names if guild_names.count(name) > 1})
        local = len(self.bot.tree.get_commands())
        return [
            ("Global commands", len(global_cmds) == 0, f"{len(global_cmds)} global (should be 0)"),
            ("Guild commands", len(guild_cmds) >= 50, f"{len(guild_cmds)} registered"),
            ("Duplicates", not duplicates, "None" if not duplicates else ", ".join(duplicates)),
            ("Local tree", local >= 50, f"{local} commands loaded"),
        ]

    def _check_embeds(self, interaction: discord.Interaction) -> list[Check]:
        samples = self._sample_embeds()
        styled = all(sample.description and sample.description.startswith("# ") for _, sample in samples)
        return [
            ("Styles", len(samples) == 5, f"{len(samples)} embed styles built"),
            ("Hierarchy", styled, "Main message rendered large" if styled else "Heading missing"),
        ]

    def _check_permissions(self, interaction: discord.Interaction) -> list[Check]:
        guild = interaction.guild
        assert guild is not None
        channel = interaction.channel
        perms = (
            channel.permissions_for(guild.me)
            if isinstance(channel, discord.abc.GuildChannel)
            else guild.me.guild_permissions
        )
        required = {
            "View Channel": perms.view_channel,
            "Send Messages": perms.send_messages,
            "Embed Links": perms.embed_links,
            "Read History": perms.read_message_history,
            "Add Reactions": perms.add_reactions,
            "Connect": perms.connect,
            "Speak": perms.speak,
        }
        return [(name, bool(ok), "Granted" if ok else "Missing") for name, ok in required.items()]

    def _check_voice(self, interaction: discord.Interaction) -> list[Check]:
        from cogs.voice import STATE_PATH, VOICE_TYPES, Voice as VoiceCog

        guild = interaction.guild
        assert guild is not None
        nacl_ok = importlib.util.find_spec("nacl") is not None
        davey_ok = importlib.util.find_spec("davey") is not None
        intents_ok = bool(self.bot.intents.voice_states)
        saved: dict[str, Any] | None = None
        try:
            data = json.loads(STATE_PATH.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                entry = data.get(str(guild.id))
                if isinstance(entry, dict):
                    saved = entry
        except (OSError, ValueError, TypeError):
            saved = None
        channel: Any = None
        if saved is not None:
            try:
                channel = guild.get_channel(int(saved.get("channel_id") or 0))
            except (TypeError, ValueError):
                channel = None
        voice_cog = self.bot.get_cog("Voice")
        watchdog_task = getattr(voice_cog, "_watchdog_task", None) if voice_cog is not None else None
        watchdog_ok = watchdog_task is not None and not watchdog_task.done()
        voice = guild.voice_client
        connected = bool(voice and VoiceCog._voice_healthy(voice))
        in_saved = bool(
            isinstance(channel, VOICE_TYPES)
            and VoiceCog._voice_healthy(voice, channel.id)
        )
        if channel is not None:
            saved_detail = f"#{channel.name}"
            saved_ok = isinstance(channel, VOICE_TYPES)
        else:
            saved_detail = "Saved channel missing" if saved is not None else "Not set — use /join"
            saved_ok = False
        current_detail = (
            f"In voice: #{voice.channel.name}"
            if connected and voice.channel is not None
            else "Disconnected"
        )
        return [
            ("Encryption (PyNaCl)", nacl_ok, "Installed" if nacl_ok else "Missing"),
            ("Voice protocol (davey)", davey_ok, "Installed" if davey_ok else "Missing"),
            ("Voice intents", intents_ok, "Enabled" if intents_ok else "Disabled"),
            ("Saved channel", saved_ok, saved_detail),
            ("Connected now", connected, current_detail),
            ("In saved channel", in_saved, "Connected to saved channel" if in_saved else "Not connected to saved channel"),
            ("Auto-rejoin watchdog", watchdog_ok, "Running" if watchdog_ok else "Not running"),
        ]

    def _check_cogs(self, interaction: discord.Interaction) -> list[Check]:
        loaded = sorted(self.bot.extensions)
        return [
            ("Extensions", len(loaded) >= 15, f"{len(loaded)} loaded"),
            ("Cogs", len(self.bot.cogs) >= 15, f"{len(self.bot.cogs)} cogs active"),
            ("Commands", len(self.bot.tree.get_commands()) >= 50, f"{len(self.bot.tree.get_commands())} slash commands"),
        ]

    def _sample_embeds(self) -> list[tuple[str, discord.Embed]]:
        return [
            ("Large message + small details", base_embed("Sample", "Main message here.\nSmaller detail below.")),
            ("Success", success_embed("Success", "Saved correctly.\nExtra detail.")),
            ("Warning", warning_embed("Warning", "Check this.\nExtra detail.")),
            ("Error", error_embed("Error", "Something failed.\nExtra detail.")),
            ("Info", info_embed("Info", "Here is information.\nExtra detail.")),
        ]

    # ---------- command ----------

    @app_commands.command(name="test", description="Run safe self-tests for the bot (owner only).")
    @app_commands.checks.cooldown(1, 10.0, key=lambda i: i.user.id)
    @app_commands.describe(
        target="Which system to test",
        send_samples="Also send sample embeds when testing embeds or all systems",
    )
    @app_commands.choices(target=TARGETS)
    @guild_only()
    @is_owner()
    async def test(
        self,
        interaction: discord.Interaction,
        target: str = "all",
        send_samples: bool = False,
    ) -> None:
        await interaction.response.defer(ephemeral=True, thinking=True)

        runners: dict[str, Any] = {
            "bot": self._check_bot,
            "database": self._check_database,
            "commands": self._check_commands,
            "embeds": self._check_embeds,
            "permissions": self._check_permissions,
            "voice": self._check_voice,
            "cogs": self._check_cogs,
        }
        if target == "all":
            selected = runners
        elif target in runners:
            selected = {target: runners[target]}
        else:
            await interaction.followup.send(embed=error_embed("Invalid Target", "Choose one of the listed test options."), ephemeral=True)
            return

        results: dict[str, list[Check]] = {}
        for name, runner in selected.items():
            try:
                result = runner(interaction)
                results[name] = await result if inspect.isawaitable(result) else result
            except Exception as exc:  # noqa: BLE001 - diagnostics should never crash the command
                results[name] = [("Test runner", False, f"{type(exc).__name__}: {exc}")]

        all_checks = [item for group in results.values() for item in group]
        passed = sum(1 for _, ok, _ in all_checks if ok)
        total = len(all_checks)
        label = next((choice.name for choice in TARGETS if choice.value == target), "All systems")

        embed = base_embed(
            f"🧪 Test Results — {label}",
            f"**{passed}/{total} checks passed.**\nNo settings were changed by these tests.",
            color=0x2ECC71 if passed == total else 0xF39C12,
        )
        for name, checks in results.items():
            group_passed = sum(1 for _, ok, _ in checks if ok)
            details = "\n".join(_line(ok, detail) for _, ok, detail in checks[:6])
            embed.add_field(
                name=f"{name.title()} — {group_passed}/{len(checks)}",
                value=details[:1000] or "No checks run.",
                inline=False,
            )
        embed.set_footer(text=f"{SERVER_NAME} • {BRAND_NAME} • Owner diagnostic")
        await interaction.followup.send(embed=embed, ephemeral=True)

        if send_samples and target in {"all", "embeds"}:
            for label_text, sample in self._sample_embeds():
                await interaction.followup.send(content=label_text, embed=sample, ephemeral=True)


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(Testing(bot))
