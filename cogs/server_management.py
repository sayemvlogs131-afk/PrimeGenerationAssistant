from __future__ import annotations

import discord
from discord import app_commands
from discord.ext import commands

from utils.checks import guild_only, is_admin
from utils.embeds import base_embed, error_embed, info_embed, success_embed


TEXT_CHANNEL_TYPES = [discord.ChannelType.text, discord.ChannelType.news]


def _ch(cid: int | None) -> str:
    return f"<#{cid}>" if cid else "`Not set`"


def _role(rid: int | None) -> str:
    return f"<@&{rid}>" if rid else "`Not set`"


def _onoff(value: int | bool | None) -> str:
    return "`Enabled`" if value else "`Disabled`"


def _selected_channel(selected: object) -> str:
    if not selected:
        return "`Pick a channel`"
    mention = getattr(selected, "mention", None)
    if mention:
        return str(mention)
    cid = getattr(selected, "id", None)
    return f"<#{cid}>" if cid else "`Pick a channel`"


def _selected_role(selected: object) -> str:
    if not selected:
        return "`Pick a role`"
    mention = getattr(selected, "mention", None)
    if mention:
        return str(mention)
    rid = getattr(selected, "id", None)
    return f"<@&{rid}>" if rid else "`Pick a role`"


def setup_home_embed(guild: discord.Guild) -> discord.Embed:
    embed = base_embed(
        "⚙️ Prime Setup Panel",
        "Set up **ᴘʀɪᴍᴇ ɢᴇɴᴇʀᴀᴛɪᴏɴ ᴀssɪsᴛᴀɴᴛ** from one place.\n\n"
        "Pick a feature below, choose your channels/roles, then press **Apply Setup**.\n"
        "I’ll save the configuration for you right away.",
        hero=False,
    )
    embed.add_field(name="What you can set up", value="Welcome • Logging • Tickets • Autorole • Automod • Levels • Suggestions", inline=False)
    embed.add_field(name="Check later", value="Use `/config view` or `/test target:all` anytime.", inline=False)
    if guild.icon:
        embed.set_thumbnail(url=guild.icon.url)
    return embed


class FeatureSelect(discord.ui.Select):
    def __init__(self) -> None:
        super().__init__(
            placeholder="Choose what to set up...",
            min_values=1,
            max_values=1,
            options=[
                discord.SelectOption(label="Welcome", value="welcome", emoji="👋", description="Welcome channel + enable"),
                discord.SelectOption(label="Logging", value="logging", emoji="📋", description="Log channels"),
                discord.SelectOption(label="Tickets", value="tickets", emoji="🎫", description="Category, log, staff role"),
                discord.SelectOption(label="Autorole", value="autorole", emoji="🎭", description="Give a role on join"),
                discord.SelectOption(label="Automod", value="automod", emoji="🛡", description="Enable filters and protection"),
                discord.SelectOption(label="Levels", value="levels", emoji="⭐", description="XP system + announce channel"),
                discord.SelectOption(label="Suggestions", value="suggestions", emoji="💡", description="Suggestion channel"),
            ],
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        view = self.view
        assert isinstance(view, SetupWizardView)
        view.feature = self.values[0]
        await view.render(interaction)


class ApplySetupButton(discord.ui.Button):
    def __init__(self) -> None:
        super().__init__(label="Apply Setup", style=discord.ButtonStyle.success)

    async def callback(self, interaction: discord.Interaction) -> None:
        view = self.view
        assert isinstance(view, SetupWizardView)
        await view.apply(interaction)


class RefreshSetupButton(discord.ui.Button):
    def __init__(self) -> None:
        super().__init__(label="Refresh", style=discord.ButtonStyle.secondary)

    async def callback(self, interaction: discord.Interaction) -> None:
        view = self.view
        assert isinstance(view, SetupWizardView)
        await view.render(interaction)


class CloseSetupButton(discord.ui.Button):
    def __init__(self) -> None:
        super().__init__(label="Close", style=discord.ButtonStyle.danger)

    async def callback(self, interaction: discord.Interaction) -> None:
        view = self.view
        assert isinstance(view, SetupWizardView)
        view.stop()
        for child in view.children:
            child.disabled = True
        await interaction.response.edit_message(embed=info_embed("Setup Closed", "Run `/setup` anytime to configure more."), view=view)


class SetupWizardView(discord.ui.View):
    def __init__(self, bot: commands.Bot, author_id: int, guild_id: int):
        super().__init__(timeout=300)
        self.bot = bot
        self.author_id = author_id
        self.guild_id = guild_id
        self.feature = "welcome"
        self.selected: dict[str, object] = {}
        self.add_item(FeatureSelect())
        self.add_item(ApplySetupButton())
        self.add_item(RefreshSetupButton())
        self.add_item(CloseSetupButton())

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.author_id:
            await interaction.response.send_message(embed=error_embed("Not for you", "Run `/setup` to open your own setup panel."), ephemeral=True)
            return False
        if not interaction.guild or interaction.guild.id != self.guild_id:
            await interaction.response.send_message(embed=error_embed("Server only", "Use `/setup` inside the server."), ephemeral=True)
            return False
        return True

    def _select(
        self,
        *,
        placeholder: str,
        attr: str,
        channel_types: list[discord.ChannelType] | None = None,
        role: bool = False,
        min_values: int = 0,
    ) -> discord.ui.Item:
        async def callback(interaction: discord.Interaction) -> None:
            for child in self.children:
                if isinstance(child, (discord.ui.ChannelSelect, discord.ui.RoleSelect)) and getattr(child, "_setup_attr", None) == attr:
                    if child.values:
                        self.selected[attr] = child.values[0]
                    else:
                        self.selected.pop(attr, None)
                    break
            await interaction.response.defer()
            await self.render(interaction)

        if role:
            item: discord.ui.Item = discord.ui.RoleSelect(placeholder=placeholder, min_values=min_values, max_values=1)
        else:
            item = discord.ui.ChannelSelect(
                placeholder=placeholder,
                min_values=min_values,
                max_values=1,
                channel_types=channel_types or [discord.ChannelType.text],
            )
        setattr(item, "_setup_attr", attr)
        item.callback = callback  # type: ignore[method-assign]
        return item

    async def build_embed(self, guild: discord.Guild) -> discord.Embed:
        settings = await self.bot.db.get_guild_settings(guild.id)
        feature = self.feature
        selected = self.selected

        if feature == "welcome":
            embed = base_embed("👋 Welcome Setup", "Choose a welcome channel, then press **Apply Setup**.", hero=False)
            embed.add_field(name="Current", value=f"Status: {_onoff(settings.get('welcome_enabled'))}\nChannel: {_ch(settings.get('welcome_channel_id'))}", inline=False)
            sel = selected.get('welcome_channel')
            embed.add_field(name="Selected", value=getattr(sel, 'mention', f"<#{getattr(sel,'id',0)}>") if sel else "`Pick a channel`", inline=False)
            embed.add_field(name="What Apply does", value="Enables welcome messages and saves the selected channel.", inline=False)
            return embed

        if feature == "logging":
            embed = base_embed("📋 Logging Setup", "Pick one main log channel, then press **Apply Setup**.", hero=False)
            embed.add_field(name="Current", value=(
                f"Default: {_ch(settings.get('log_channel_id'))}\n"
                f"Mod: {_ch(settings.get('modlog_channel_id'))}\n"
                f"Messages: {_ch(settings.get('message_log_channel_id'))}\n"
                f"Members: {_ch(settings.get('member_log_channel_id'))}\n"
                f"Server: {_ch(settings.get('server_log_channel_id'))}"
            ), inline=False)
            embed.add_field(name="Selected", value=_selected_channel(selected.get('log_all')), inline=False)
            embed.add_field(name="What Apply does", value="Sets the selected channel as the default/mod/message/member/server log channel (full logging setup).", inline=False)
            return embed

        if feature == "tickets":
            embed = base_embed("🎫 Ticket Setup", "Choose a ticket category, log channel, and staff role.", hero=False)
            embed.add_field(name="Current", value=(
                f"Category: {_ch(settings.get('ticket_category_id'))}\n"
                f"Log: {_ch(settings.get('ticket_log_channel_id'))}\n"
                f"Staff Role: {_role(settings.get('ticket_staff_role_id'))}\n"
                f"Panel: {_ch(settings.get('ticket_panel_channel_id'))}"
            ), inline=False)
            embed.add_field(name="Selected", value=(
                f"Category: {getattr(selected.get('ticket_category'), 'name', '`Pick a category`')}\n"
                f"Log: {_selected_channel(selected.get('ticket_log'))}\n"
                f"Staff role: {_selected_role(selected.get('ticket_role'))}"
            ), inline=False)
            embed.add_field(name="What Apply does", value="Saves ticket settings so users can open tickets. You can post a panel later with `/ticket panel`.", inline=False)
            return embed

        if feature == "autorole":
            embed = base_embed("🎭 Autorole Setup", "Pick a role to give new members automatically.", hero=False)
            embed.add_field(name="Current", value=f"Status: {_onoff(settings.get('autorole_enabled'))}", inline=False)
            rows = await self.bot.db.fetchall("SELECT role_id, bot_only, user_only FROM autoroles WHERE guild_id = ? LIMIT 5", (guild.id,))
            def _mode(r) -> str:
                if r["bot_only"]:
                    return "bots"
                if r["user_only"]:
                    return "humans"
                return "everyone"
            current_roles = '\n'.join(f"{_role(int(r['role_id']))} • `{_mode(r)}`" for r in rows) if rows else '`No autoroles set`'
            embed.add_field(name="Current roles", value=current_roles, inline=False)
            embed.add_field(name="Selected", value=_selected_role(selected.get('autorole_role')), inline=False)
            embed.add_field(name="What Apply does", value="Enables autorole and adds the selected role (Everyone mode).", inline=False)
            return embed

        if feature == "automod":
            embed = base_embed("🛡 Automod Setup", "Turn on automod with safe defaults for this server.", hero=False)
            embed.add_field(name="Current", value=(
                f"Status: {_onoff(settings.get('automod_enabled'))}\n"
                f"Spam: {_onoff(settings.get('automod_spam_enabled'))} | Mentions: {_onoff(settings.get('automod_mentions_enabled'))}\n"
                f"Invites: {_onoff(settings.get('automod_invites_enabled'))} | Bad words: {_onoff(settings.get('automod_badwords_enabled'))}\n"
                f"Raid protection: {_onoff(settings.get('raid_protection_enabled'))} | Action: `{settings.get('automod_action','warn')}`"
            ), inline=False)
            embed.add_field(name="What Apply does", value="Enables automod + spam/mentions/invites/bad-words/duplicates + raid protection. Existing limits are kept.", inline=False)
            return embed

        if feature == "levels":
            embed = base_embed("⭐ Levels Setup", "Enable XP and choose where level-ups are announced.", hero=False)
            embed.add_field(name="Current", value=(
                f"Status: {_onoff(settings.get('level_enabled'))}\n"
                f"Announce: {_ch(settings.get('level_announce_channel_id'))}\n"
                f"Cooldown: `{settings.get('level_cooldown_seconds', 60)}s` | XP: `{settings.get('level_min_xp',15)}-{settings.get('level_max_xp',25)}`"
            ), inline=False)
            embed.add_field(name="Selected announce channel", value=_selected_channel(selected.get('level_channel')) if selected.get('level_channel') else "`No change`", inline=False)
            embed.add_field(name="What Apply does", value="Enables leveling and saves the selected announce channel (if chosen).", inline=False)
            return embed

        embed = base_embed("💡 Suggestions Setup", "Choose the channel where suggestions will be posted.", hero=False)
        embed.add_field(name="Current", value=f"Channel: {_ch(settings.get('suggest_channel_id'))}", inline=False)
        embed.add_field(name="Selected", value=_selected_channel(selected.get('suggest_channel')), inline=False)
        embed.add_field(name="What Apply does", value="Saves the suggestion channel. Members can then use `/suggest`.", inline=False)
        return embed

    def _build_controls(self) -> None:
        keep = [c for c in self.children if isinstance(c, (FeatureSelect, ApplySetupButton, RefreshSetupButton, CloseSetupButton))]
        self.clear_items()
        for item in keep:
            if isinstance(item, FeatureSelect):
                for opt in item.options:
                    opt.default = opt.value == self.feature
                self.add_item(item)
                break

        if self.feature == "welcome":
            self.add_item(self._select(placeholder="Select welcome channel", attr="welcome_channel", channel_types=TEXT_CHANNEL_TYPES, min_values=1))
        elif self.feature == "logging":
            # One channel = quick full setup (applies to all log types).
            self.add_item(self._select(placeholder="Select main log channel (applies to all logs)", attr="log_all", channel_types=TEXT_CHANNEL_TYPES, min_values=1))
        elif self.feature == "tickets":
            self.add_item(self._select(placeholder="Ticket category", attr="ticket_category", channel_types=[discord.ChannelType.category], min_values=1))
            self.add_item(self._select(placeholder="Ticket log channel", attr="ticket_log", channel_types=TEXT_CHANNEL_TYPES, min_values=1))
            self.add_item(self._select(placeholder="Ticket staff role", attr="ticket_role", role=True, min_values=1))
        elif self.feature == "autorole":
            self.add_item(self._select(placeholder="Role to auto-assign on join", attr="autorole_role", role=True, min_values=1))
        elif self.feature == "levels":
            self.add_item(self._select(placeholder="Level-up announce channel (optional)", attr="level_channel", channel_types=TEXT_CHANNEL_TYPES, min_values=0))
        elif self.feature == "suggestions":
            self.add_item(self._select(placeholder="Suggestions channel", attr="suggest_channel", channel_types=TEXT_CHANNEL_TYPES, min_values=1))
        # automod: no selectors

        for item in keep:
            if isinstance(item, (ApplySetupButton, RefreshSetupButton, CloseSetupButton)):
                self.add_item(item)

    async def render(self, interaction: discord.Interaction) -> None:
        assert interaction.guild
        self._build_controls()
        embed = await self.build_embed(interaction.guild)
        if interaction.response.is_done():
            await interaction.edit_original_response(embed=embed, view=self)
        else:
            await interaction.response.edit_message(embed=embed, view=self)

    async def apply(self, interaction: discord.Interaction) -> None:
        assert interaction.guild
        guild = interaction.guild
        await self.bot.db.ensure_guild(guild.id)
        feature = self.feature
        s = self.selected

        try:
            if feature == "welcome":
                selected = s.get("welcome_channel")
                channel = guild.get_channel(getattr(selected, "id", 0))
                if not isinstance(channel, (discord.TextChannel, discord.Thread)):
                    await interaction.response.send_message(embed=error_embed("Pick a channel", "Select a welcome text channel first."), ephemeral=True)
                    return
                await self.bot.db.set_guild_setting(guild.id, "welcome_enabled", 1)
                await self.bot.db.set_guild_setting(guild.id, "welcome_channel_id", channel.id)
                msg = f"Welcome is now enabled in {channel.mention}."

            elif feature == "logging":
                channel = s.get("log_all")
                resolved = guild.get_channel(getattr(channel, "id", 0))
                if not isinstance(resolved, (discord.TextChannel, discord.Thread)):
                    await interaction.response.send_message(embed=error_embed("Pick a channel", "Select a text channel for logs."), ephemeral=True)
                    return
                for col in [
                    "log_channel_id",
                    "modlog_channel_id",
                    "message_log_channel_id",
                    "member_log_channel_id",
                    "server_log_channel_id",
                ]:
                    await self.bot.db.set_guild_setting(guild.id, col, resolved.id)
                msg = f"Logging fully set up. All logs will go to {resolved.mention}."

            elif feature == "tickets":
                category = guild.get_channel(getattr(s.get("ticket_category"), "id", 0))
                log_channel = guild.get_channel(getattr(s.get("ticket_log"), "id", 0))
                role = guild.get_role(getattr(s.get("ticket_role"), "id", 0))
                if not isinstance(category, discord.CategoryChannel) or not isinstance(log_channel, (discord.TextChannel, discord.Thread)) or not isinstance(role, discord.Role):
                    await interaction.response.send_message(embed=error_embed("Missing selections", "Select a ticket category, ticket log channel, and staff role."), ephemeral=True)
                    return
                me = guild.me
                overwrites_ok = bool(me and category.permissions_for(me).manage_channels)
                await self.bot.db.set_guild_setting(guild.id, "ticket_category_id", category.id)
                await self.bot.db.set_guild_setting(guild.id, "ticket_log_channel_id", log_channel.id)
                await self.bot.db.set_guild_setting(guild.id, "ticket_staff_role_id", role.id)
                extra = "" if overwrites_ok else "\n⚠️ I may need **Manage Channels** in that category to create ticket channels."
                msg = f"Tickets fully set up. Category: **{category.name}** • Log: {log_channel.mention} • Staff: {role.mention}.{extra}\nUse `/ticket panel` when you want to post the button panel."

            elif feature == "autorole":
                selected = s.get("autorole_role")
                role = guild.get_role(getattr(selected, "id", 0))
                if not isinstance(role, discord.Role):
                    await interaction.response.send_message(embed=error_embed("Pick a role", "Select a role to auto-assign."), ephemeral=True)
                    return
                await self.bot.db.execute(
                    "INSERT OR REPLACE INTO autoroles (guild_id, role_id, bot_only, user_only) VALUES (?, ?, ?, ?)",
                    (guild.id, role.id, 0, 0),
                )
                await self.bot.db.set_guild_setting(guild.id, "autorole_enabled", 1)
                msg = f"Autorole enabled. New members will receive {role.mention}."

            elif feature == "automod":
                for key in [
                    "automod_enabled",
                    "automod_spam_enabled",
                    "automod_mentions_enabled",
                    "automod_invites_enabled",
                    "automod_badwords_enabled",
                    "automod_duplicate_enabled",
                    "raid_protection_enabled",
                ]:
                    await self.bot.db.set_guild_setting(guild.id, key, 1)
                msg = "Automod is enabled with spam, mentions, invites, bad-words, duplicate, and raid protection."

            elif feature == "levels":
                await self.bot.db.set_guild_setting(guild.id, "level_enabled", 1)
                selected = s.get("level_channel")
                channel = guild.get_channel(getattr(selected, "id", 0)) if selected else None
                if isinstance(channel, (discord.TextChannel, discord.Thread)):
                    await self.bot.db.set_guild_setting(guild.id, "level_announce_channel_id", channel.id)
                    msg = f"Levels enabled. Announcements: {channel.mention}."
                else:
                    msg = "Levels enabled. (No announce channel changed.)"

            elif feature == "suggestions":
                selected = s.get("suggest_channel")
                channel = guild.get_channel(getattr(selected, "id", 0))
                if not isinstance(channel, (discord.TextChannel, discord.Thread)):
                    await interaction.response.send_message(embed=error_embed("Pick a channel", "Select a suggestions channel first."), ephemeral=True)
                    return
                await self.bot.db.set_guild_setting(guild.id, "suggest_channel_id", channel.id)
                msg = f"Suggestions channel set to {channel.mention}."

            else:
                await interaction.response.send_message(embed=error_embed("Unknown feature", "Please choose a setup option."), ephemeral=True)
                return

            await interaction.response.send_message(embed=success_embed("Setup Applied", msg), ephemeral=True)
            # refresh the panel
            try:
                embed = await self.build_embed(guild)
                await interaction.message.edit(embed=embed, view=self)  # type: ignore[union-attr]
            except Exception:
                pass

        except Exception as exc:  # noqa: BLE001
            err = error_embed("Setup Failed", f"Could not apply setup: {exc}")
            if interaction.response.is_done():
                await interaction.followup.send(embed=err, ephemeral=True)
            else:
                await interaction.response.send_message(embed=err, ephemeral=True)


class ServerManagement(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    @app_commands.command(name="setup", description="Interactive setup panel for Prime Generation.")
    @guild_only()
    @is_admin()
    @app_commands.checks.cooldown(2, 10.0, key=lambda i: (i.guild_id, i.user.id))
    async def setup_cmd(self, interaction: discord.Interaction):
        assert interaction.guild
        view = SetupWizardView(self.bot, interaction.user.id, interaction.guild.id)
        view._build_controls()
        embed = await view.build_embed(interaction.guild)
        await interaction.response.send_message(embed=embed, view=view, ephemeral=True)

    @app_commands.command(name="serverstats", description="Show server statistics.")
    @guild_only()
    @app_commands.checks.cooldown(3, 10.0, key=lambda i: (i.guild_id, i.user.id))
    async def serverstats(self, interaction: discord.Interaction):
        g = interaction.guild
        assert g
        humans = sum(1 for m in g.members if not m.bot)
        bots = sum(1 for m in g.members if m.bot)
        text_channels = sum(1 for c in g.channels if isinstance(c, discord.TextChannel))
        voice_channels = sum(1 for c in g.channels if isinstance(c, discord.VoiceChannel))
        categories = sum(1 for c in g.channels if isinstance(c, discord.CategoryChannel))

        embed = base_embed(f"📊 Server Stats — {g.name}", hero=False)
        if g.icon:
            embed.set_thumbnail(url=g.icon.url)
        embed.add_field(name="Members", value=f"Total: **{g.member_count or len(g.members)}**\nHumans: **{humans}**\nBots: **{bots}**", inline=True)
        embed.add_field(name="Channels", value=f"Text: **{text_channels}**\nVoice: **{voice_channels}**\nCategories: **{categories}**", inline=True)
        embed.add_field(name="Roles", value=str(len(g.roles)), inline=True)
        embed.add_field(name="Boost Level", value=str(g.premium_tier), inline=True)
        embed.add_field(name="Boosts", value=str(g.premium_subscription_count or 0), inline=True)
        embed.add_field(name="Created", value=f"<t:{int(g.created_at.timestamp())}:F>", inline=False)
        await interaction.response.send_message(embed=embed)


async def setup(bot: commands.Bot):
    await bot.add_cog(ServerManagement(bot))
