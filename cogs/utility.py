from __future__ import annotations

import importlib.util
import platform
import re

import discord
from discord import app_commands
from discord.ext import commands

from config import APP_ID, BRAND_NAME, SERVER_NAME, settings
from utils.checks import guild_only, is_admin
from utils.embeds import base_embed, error_embed, success_embed
from utils.helpers import format_timedelta

INVITE_URL = discord.utils.oauth_url(
    APP_ID,
    permissions=discord.Permissions(administrator=True),
    scopes=("bot", "applications.commands"),
)


def help_home_embed(interaction: discord.Interaction) -> discord.Embed:
    embed = base_embed(
        "✨  ᴘʀɪᴍᴇ ɢᴇɴᴇʀᴀᴛɪᴏɴ ᴀssɪsᴛᴀɴᴛ — Help",
        "Welcome to **ᴘʀɪᴍᴇ ɢᴇɴᴇʀᴀᴛɪᴏɴ ᴀssɪsᴛᴀɴᴛ**.\n"
        "Your premium control panel for **ᴘʀɪᴍᴇ ɢᴇɴᴇʀᴀᴛɪᴏɴ**.\n\n"
        "Choose a category below to explore every command.",
    )
    embed.add_field(name="🚀 Quick Start", value="`/setup` → configure features\n`/config view` → check settings\n`/join` → stay in voice", inline=False)
    embed.add_field(name="💎 Highlights", value="Moderation • Automod • Auto Responses • Tickets • Levels • Giveaways • Updates • Suggestions • Logs", inline=False)
    if interaction.guild and interaction.guild.icon:
        embed.set_thumbnail(url=interaction.guild.icon.url)
    return embed


class HelpView(discord.ui.View):
    def __init__(self, author_id: int):
        super().__init__(timeout=180)
        self.author_id = author_id
        self.add_item(discord.ui.Button(label="🔗 Invite", style=discord.ButtonStyle.link, url=INVITE_URL, row=1))

    @discord.ui.button(label="🏠 Home", style=discord.ButtonStyle.primary, row=1)
    async def home_button(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        await interaction.response.edit_message(embed=help_home_embed(interaction), view=self)

    @discord.ui.button(label="✕ Close", style=discord.ButtonStyle.danger, row=1)
    async def close_button(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        self.stop()
        await interaction.response.edit_message(content="Help closed. Run `/help` to reopen.", embed=None, view=None)

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.author_id:
            await interaction.response.send_message(embed=error_embed("Not for you", "Run `/help` to open your own help menu."), ephemeral=True)
            return False
        return True

    @discord.ui.select(
        placeholder="✨ Choose a command category...",
        options=[
            discord.SelectOption(label="Moderation", value="mod", emoji="🛡️", description="Ban, kick, timeout, warn, clear, lock"),
            discord.SelectOption(label="Automod", value="automod", emoji="🤖", description="Anti-spam, filters, raid protection"),
            discord.SelectOption(label="Auto Responses", value="autoresponses", emoji="💬", description="Saved replies triggered by words or phrases"),
            discord.SelectOption(label="Tickets", value="tickets", emoji="🎫", description="Support ticket system"),
            discord.SelectOption(label="Welcome", value="welcome", emoji="👋", description="Welcome and farewell messages"),
            discord.SelectOption(label="Logging", value="logging", emoji="📜", description="Server event logs"),
            discord.SelectOption(label="Roles", value="roles", emoji="🎭", description="Autoroles and reaction roles"),
            discord.SelectOption(label="Giveaways", value="giveaways", emoji="🎉", description="Giveaway system"),
            discord.SelectOption(label="Levels", value="levels", emoji="🏆", description="XP and leveling"),
            discord.SelectOption(label="Suggestions", value="suggestions", emoji="💡", description="Suggestion system"),
            discord.SelectOption(label="Utility", value="utility", emoji="🧰", description="General utility commands"),
            discord.SelectOption(label="Configuration", value="config", emoji="⚙️", description="Server configuration"),
        ]
    )
    async def select_category(self, interaction: discord.Interaction, select: discord.ui.Select):
        cat = select.values[0]
        pages = {
            "mod": ("🛡️ Moderation", [
                "`/ban` — Ban a member",
                "`/unban` — Unban a user by ID",
                "`/kick` — Kick a member",
                "`/timeout` — Timeout a member (e.g. 10m, 1h, 1d)",
                "`/untimeout` — Remove a timeout",
                "`/warn` — Warn a member",
                "`/warnings` — View warnings for a member",
                "`/clearwarn` — Remove a warning by ID",
                "`/clear` — Delete messages (1-100)",
                "`/slowmode` — Set channel slowmode",
                "`/lock` / `/unlock` — Lock/unlock a channel",
                "`/nick` — Change a member nickname",
                "`/role-add` / `/role-remove` — Manage roles",
                "`/modstats` — Moderation statistics",
            ]),
            "automod": ("🤖 Automod & Anti-Raid", [
                "`/automod status` — View automod settings",
                "`/automod toggle` — Enable/disable automod",
                "`/automod raid-protection` — Toggle raid protection",
                "`/automod set-action` — warn / timeout / delete",
                "`/automod set-filter` — Toggle individual filters",
                "`/automod set-limits` — Configure thresholds",
                "`/automod add-word` / `remove-word` / `list-words`",
                "`/automod whitelist-role` / `unwhitelist-role`",
                "`/automod whitelist-channel` / `unwhitelist-channel`",
            ]),
            "autoresponses": ("💬 Auto Responses", [
                "`/autorespons add` — Save a reply for a word or phrase (admin)",
                "`/autorespons remove` — Remove a saved reply (admin)",
                "`/autorespons list` — List saved replies for this server (admin)",
                "When someone types the trigger as a whole word or phrase (case-insensitive), the bot replies once with the saved message and never pings anyone.",
            ]),
            "tickets": ("🎫 Tickets", [
                "`/ticket setup` — Configure ticket system",
                "`/ticket panel` — Post a ticket panel",
                "`/ticket close` / `/ticket reopen`",
                "`/ticket claim` — Claim a ticket",
                "`/ticket add` / `/ticket remove` — Add/remove members",
                "`/ticket transcript` — Generate transcript",
            ]),
            "welcome": ("👋 Welcome & Farewell", [
                "`/welcome setup` — Enable and configure welcome",
                "`/welcome channel` — Set welcome channel",
                "`/welcome message` — Set template ({user} {server} {member_count} etc.)",
                "`/welcome test` — Send a test welcome",
                "`/welcome disable` — Disable welcome",
                "`/farewell setup` / `channel` / `message` / `test` / `disable`",
            ]),
            "logging": ("📜 Logging", [
                "`/config set-log-channel` — Default log channel",
                "`/config set-modlog-channel` — Moderation logs",
                "`/config set-message-log-channel` — Message edits/deletes",
                "`/config set-member-log-channel` — Member joins/leaves/roles",
                "`/config set-server-log-channel` — Channel/role changes",
                "Logs are automatic once channels are configured.",
            ]),
            "roles": ("🎭 Roles", [
                "`/autorole setup` — Quick setup autorole",
                "`/autorole add` / `remove` / `view` / `enable` / `disable` / `clear`",
                "`/reactionrole create` — Create a role panel",
                "`/reactionrole add` — Add a role to a panel",
                "`/reactionrole remove` / `delete` / `list`",
            ]),
            "giveaways": ("🎉 Giveaways", [
                "`/giveaway create` — Create a giveaway (button **or** 🎉 reaction entry)",
                "`/giveaway end` — End a giveaway early (recounts reactions first)",
                "`/giveaway sync` — Recount reactions & recover entries made while offline",
                "`/giveaway reroll` — Reroll a winner (skips previous winners when possible)",
                "`/giveaway cancel` — Cancel a giveaway",
                "`/giveaway list` — List active giveaways with entry counts",
            ]),
            "levels": ("🏆 Levels & XP", [
                "`/rank` — View your rank",
                "`/leaderboard` — Server leaderboard",
                "`/levels setup` — Configure leveling",
                "`/levels enable` / `disable`",
                "`/levels set-announce-channel`",
                "`/levels add-reward` / `remove-reward` / `rewards`",
                "`/levels disable-channel` / `enable-channel`",
            ]),
            "suggestions": ("💡 Suggestions", [
                "`/suggest` — Submit a suggestion",
                "`/suggestions setup` — Set suggestion channel",
                "`/suggestion approve` / `deny` / `consider`",
            ]),
            "utility": ("🧰 Utility", [
                "`/ping` — Bot latency",
                "`/help` — This help menu",
                "`/botinfo` — Bot information",
                "`/serverinfo` — Server information",
                "`/userinfo` — User information",
                "`/avatar` — Show a user's avatar",
                "`/roleinfo` — Role information",
                "`/channelinfo` — Channel information",
                "`/uptime` — Bot uptime",
                "`/invite` — Invite link",
                "`/poll` — Create a simple poll",
                "`/join` — Join your voice channel (stays until PC shuts down)",
                "`/leave` — Leave voice manually",
                "`/voice-status` — Check saved voice channel",
                "`/embed` — Create a custom embed (admin)",
                "`/announce` — Send an announcement (admin)",
            ]),
            "config": ("⚙️ Configuration", [
                "`/setup` — Guided setup overview",
                "`/config view` — View all settings",
                "`/config reset` — Reset a section (with confirmation)",
                "`/config set-log-channel` (+ mod/message/member/server)",
                "`/updates channel` — Set the automatic update announcement channel",
                "`/updates disable` — Turn off update announcements",
                "`/updates latest` — Preview the latest bot update notes",
                "`/updates status` — Check update announcement setup",
                "`/serverstats` — Server statistics",
                "`/backup-db` — Create a database backup",
                "`/test` — Run safe self-tests (owner)",
            ]),
        }
        title, items = pages[cat]
        embed = base_embed(title, "\n".join(items), hero=False)
        embed.set_footer(text=f"{SERVER_NAME} • {BRAND_NAME} • Use /help anytime")
        await interaction.response.edit_message(embed=embed, view=self)


class Utility(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    @app_commands.command(name="ping", description="Check bot latency.")
    @app_commands.checks.cooldown(3, 10.0, key=lambda i: i.user.id)
    async def ping(self, interaction: discord.Interaction):
        latency = round(self.bot.latency * 1000)
        color = 0x2ECC71 if latency < 150 else (0xF39C12 if latency < 300 else 0xE74C3C)
        embed = base_embed("🏓  Pong!", f"**Gateway Latency:** `{latency} ms`", color=color)
        await interaction.response.send_message(embed=embed)

    @app_commands.command(name="help", description="Show the help menu.")
    @app_commands.checks.cooldown(3, 10.0, key=lambda i: i.user.id)
    async def help(self, interaction: discord.Interaction):
        embed = help_home_embed(interaction)
        view = HelpView(interaction.user.id)
        await interaction.response.send_message(embed=embed, view=view, ephemeral=True)

    @app_commands.command(name="botinfo", description="Show bot information.")
    @app_commands.checks.cooldown(3, 10.0, key=lambda i: i.user.id)
    async def botinfo(self, interaction: discord.Interaction):
        bot = self.bot
        u = bot.user
        embed = base_embed("🤖  Bot Information", f"**{BRAND_NAME}**\nPremium management bot for **{SERVER_NAME}**.")
        embed.set_thumbnail(url=u.display_avatar.url if u else None)
        embed.add_field(name="🪪 Bot", value=f"{u} (`{u.id}`)" if u else "Unknown", inline=True)
        embed.add_field(name="🌐 Servers", value=str(len(bot.guilds)), inline=True)
        embed.add_field(name="📡 Latency", value=f"{round(bot.latency*1000)} ms", inline=True)
        embed.add_field(name="🐍 Python", value=platform.python_version(), inline=True)
        embed.add_field(name="📦 discord.py", value=discord.__version__, inline=True)
        embed.add_field(name="💾 Database", value=getattr(bot.db, "backend", "SQLite (local)"), inline=True)
        voice_ready = "Ready" if importlib.util.find_spec("nacl") else "Unavailable"
        embed.add_field(name="🎙️ Voice", value=voice_ready, inline=True)
        uptime = discord.utils.utcnow() - bot.start_time  # type: ignore
        embed.add_field(name="⏱️ Uptime", value=format_timedelta(uptime), inline=True)
        await interaction.response.send_message(embed=embed)

    @app_commands.command(name="serverinfo", description="Show server information.")
    @guild_only()
    @app_commands.checks.cooldown(3, 10.0, key=lambda i: (i.guild_id, i.user.id))
    async def serverinfo(self, interaction: discord.Interaction):
        g = interaction.guild
        assert g
        embed = base_embed(f"🏰  Server Info — {g.name}", g.description or "No server description set.")
        if g.icon:
            embed.set_thumbnail(url=g.icon.url)
        embed.add_field(name="👑 Owner", value=f"<@{g.owner_id}>", inline=True)
        embed.add_field(name="🆔 Server ID", value=str(g.id), inline=True)
        embed.add_field(name="📅 Created", value=f"<t:{int(g.created_at.timestamp())}:R>", inline=True)
        embed.add_field(name="👥 Members", value=str(g.member_count or len(g.members)), inline=True)
        embed.add_field(name="💬 Channels", value=str(len(g.channels)), inline=True)
        embed.add_field(name="🎭 Roles", value=str(len(g.roles)), inline=True)
        embed.add_field(name="🚀 Boosts", value=str(g.premium_subscription_count or 0), inline=True)
        embed.add_field(name="🔒 Verification", value=str(g.verification_level).title(), inline=True)
        embed.add_field(name="✨ Boost Tier", value=str(g.premium_tier), inline=True)
        await interaction.response.send_message(embed=embed)

    @app_commands.command(name="userinfo", description="Show information about a user.")
    @app_commands.describe(member="Member to view")
    @guild_only()
    @app_commands.checks.cooldown(3, 10.0, key=lambda i: (i.guild_id, i.user.id))
    async def userinfo(self, interaction: discord.Interaction, member: discord.Member | None = None):
        assert interaction.guild
        m = member or interaction.user
        if not isinstance(m, discord.Member):
            return await interaction.response.send_message(embed=error_embed("Member Not Found", "I couldn't resolve that member in this server."), ephemeral=True)
        roles = [r.mention for r in m.roles if r.name != "@everyone"]
        embed = base_embed(f"👤  User Info — {m.display_name}", f"{m.mention}")
        embed.set_thumbnail(url=m.display_avatar.url)
        embed.add_field(name="🪪 User", value=f"{m}\n`{m.id}`", inline=True)
        embed.add_field(name="🤖 Bot", value="Yes" if m.bot else "No", inline=True)
        embed.add_field(name="📅 Joined", value=f"<t:{int(m.joined_at.timestamp())}:R>" if m.joined_at else "Unknown", inline=True)
        embed.add_field(name="🗓️ Created", value=f"<t:{int(m.created_at.timestamp())}:R>", inline=True)
        embed.add_field(name="🏷️ Top Role", value=m.top_role.mention if m.top_role.name != "@everyone" else "None", inline=True)
        embed.add_field(name="🎨 Color", value=str(m.color), inline=True)
        embed.add_field(name=f"🎭 Roles ({len(roles)})", value=", ".join(roles[:20])[:1000] if roles else "None", inline=False)
        await interaction.response.send_message(embed=embed)

    @app_commands.command(name="avatar", description="Show a user's avatar.")
    @app_commands.describe(member="Member to view")
    @app_commands.checks.cooldown(3, 10.0, key=lambda i: i.user.id)
    async def avatar(self, interaction: discord.Interaction, member: discord.Member | None = None):
        m = member or interaction.user
        embed = base_embed(f"🖼️  Avatar — {m.display_name}", f"[Open original]({m.display_avatar.url})")
        embed.set_image(url=m.display_avatar.url)
        await interaction.response.send_message(embed=embed)

    @app_commands.command(name="roleinfo", description="Show information about a role.")
    @app_commands.describe(role="Role to inspect")
    @guild_only()
    @app_commands.checks.cooldown(2, 10.0, key=lambda i: (i.guild_id, i.user.id))
    async def roleinfo(self, interaction: discord.Interaction, role: discord.Role):
        embed = base_embed(f"🎭  Role Info — {role.name}", f"{role.mention}", color=role.color.value if role.color.value else settings.default_color)
        embed.add_field(name="🆔 ID", value=str(role.id), inline=True)
        embed.add_field(name="🎨 Color", value=str(role.color), inline=True)
        embed.add_field(name="👥 Members", value=str(len(role.members)), inline=True)
        embed.add_field(name="🔔 Mentionable", value=str(role.mentionable), inline=True)
        embed.add_field(name="📌 Hoisted", value=str(role.hoist), inline=True)
        embed.add_field(name="📊 Position", value=str(role.position), inline=True)
        await interaction.response.send_message(embed=embed)

    @app_commands.command(name="channelinfo", description="Show information about a channel.")
    @app_commands.describe(channel="Channel to inspect")
    @guild_only()
    @app_commands.checks.cooldown(3, 10.0, key=lambda i: (i.guild_id, i.user.id))
    async def channelinfo(self, interaction: discord.Interaction, channel: discord.abc.GuildChannel | None = None):
        ch = channel or interaction.channel
        if not isinstance(ch, (discord.abc.GuildChannel, discord.Thread)):
            return await interaction.response.send_message(embed=error_embed("Invalid Channel", "Choose a server channel."), ephemeral=True)
        embed = base_embed(f"📺  Channel Info — {ch.name}", f"{getattr(ch, 'mention', ch.name)}")
        embed.add_field(name="🆔 ID", value=str(ch.id), inline=True)
        embed.add_field(name="📂 Type", value=str(ch.type), inline=True)
        embed.add_field(name="📅 Created", value=f"<t:{int(ch.created_at.timestamp())}:R>", inline=True)
        if isinstance(ch, discord.Thread):
            embed.add_field(name="🧵 Thread", value=f"Parent: {ch.parent.mention if ch.parent else 'Unknown'}", inline=True)
            embed.add_field(name="🐢 Slowmode", value=f"{ch.slowmode_delay}s", inline=True)
            embed.add_field(name="🔒 Locked", value=str(ch.locked), inline=True)
        elif isinstance(ch, discord.TextChannel):
            embed.add_field(name="📝 Topic", value=ch.topic or "None", inline=False)
            embed.add_field(name="🐢 Slowmode", value=f"{ch.slowmode_delay}s", inline=True)
            embed.add_field(name="🔞 NSFW", value=str(ch.is_nsfw()), inline=True)
        await interaction.response.send_message(embed=embed)

    @app_commands.command(name="uptime", description="Show how long the bot has been running.")
    @app_commands.checks.cooldown(3, 10.0, key=lambda i: i.user.id)
    async def uptime(self, interaction: discord.Interaction):
        delta = discord.utils.utcnow() - self.bot.start_time  # type: ignore
        embed = base_embed("⏱️  Uptime", f"I've been online for **{format_timedelta(delta)}**.\n\nRunning smoothly for **{SERVER_NAME}** ✨")
        await interaction.response.send_message(embed=embed)

    @app_commands.command(name="invite", description="Get the bot invite / Add to My Apps link.")
    @app_commands.checks.cooldown(3, 10.0, key=lambda i: (i.guild_id, i.user.id) if i.guild_id else i.user.id)
    async def invite(self, interaction: discord.Interaction):
        app_id = interaction.client.application_id or self.bot.application_id
        guild_url = INVITE_URL
        user_url = f"https://discord.com/oauth2/authorize?client_id={app_id}&integration_type=1&scope=applications.commands" if app_id else None
        embed = base_embed("🔗 Add Prime Generation Assistant", "Use the links below to add the app.", hero=False)
        embed.add_field(name="Add to Server", value=f"[Invite to a server]({guild_url})", inline=False)
        if user_url:
            embed.add_field(name="Add to My Apps", value=f"[Add to your account / My Apps]({user_url})", inline=False)
        embed.add_field(name="Tip", value="After adding to **My Apps**, you can use supported commands in DMs. Server-management commands still need to run inside a server.", inline=False)
        await interaction.response.send_message(embed=embed, ephemeral=True)

    @app_commands.command(name="poll", description="Create a simple poll.")
    @app_commands.describe(question="Poll question", option1="Option 1", option2="Option 2", option3="Option 3", option4="Option 4", option5="Option 5")
    @guild_only()
    @app_commands.checks.cooldown(3, 10.0, key=lambda i: (i.guild_id, i.user.id))
    async def poll(self, interaction: discord.Interaction, question: app_commands.Range[str, 1, 253], option1: app_commands.Range[str, 1, 100], option2: app_commands.Range[str, 1, 100], option3: app_commands.Range[str, 1, 100] | None = None, option4: app_commands.Range[str, 1, 100] | None = None, option5: app_commands.Range[str, 1, 100] | None = None):
        question = question.strip()
        if not question:
            return await interaction.response.send_message(embed=error_embed("Invalid Question", "Please provide a poll question."), ephemeral=True)
        options = [o for o in [option1, option2, option3, option4, option5] if o]
        emojis = ["1️⃣", "2️⃣", "3️⃣", "4️⃣", "5️⃣"]
        desc = "\n".join(f"{emojis[i]}  {opt}" for i, opt in enumerate(options))
        embed = base_embed(f"📊  {question}", desc, hero=False)
        embed.add_field(name="📌 How to vote", value="React with the matching number below.", inline=False)
        embed.set_footer(text=f"Poll by {interaction.user} • {SERVER_NAME} • {BRAND_NAME}")
        await interaction.response.send_message(embed=embed)
        msg = await interaction.original_response()
        for i in range(len(options)):
            try:
                await msg.add_reaction(emojis[i])
            except Exception:
                pass

    @app_commands.command(name="embed", description="Create a custom embed message (admin).")
    @app_commands.describe(channel="Channel to send to", title="Embed title", description="Embed description", color="Hex color like #2B2D7F (optional)")
    @guild_only()
    @is_admin()
    @app_commands.checks.bot_has_permissions(send_messages=True, embed_links=True)
    @app_commands.checks.cooldown(2, 15.0, key=lambda i: (i.guild_id, i.user.id))
    async def embed_cmd(self, interaction: discord.Interaction, channel: discord.TextChannel, title: app_commands.Range[str, 1, 253], description: app_commands.Range[str, 1, 4000], color: str | None = None):
        assert interaction.guild and isinstance(interaction.user, discord.Member)
        title = title.strip()
        if not title:
            return await interaction.response.send_message(embed=error_embed("Invalid Title", "Please provide an embed title."), ephemeral=True)
        perms = channel.permissions_for(interaction.guild.me)
        if not (perms.send_messages and perms.embed_links):
            return await interaction.response.send_message(embed=error_embed("Missing Channel Permissions", f"I need Send Messages + Embed Links in {channel.mention}."), ephemeral=True)
        c = settings.default_color
        if color:
            raw_color = color.strip()
            if not re.fullmatch(r"#?[0-9a-fA-F]{6}", raw_color):
                return await interaction.response.send_message(embed=error_embed("Invalid Color", "Use a 6-digit hex color like `#2B2D7F`."), ephemeral=True)
            c = int(raw_color.lstrip('#'), 16)
        embed = base_embed(f"✨  {title}", description, color=c)
        if interaction.guild and interaction.guild.icon:
            embed.set_thumbnail(url=interaction.guild.icon.url)
            embed.set_author(name=interaction.guild.name, icon_url=interaction.guild.icon.url)
        embed.set_footer(text=f"{SERVER_NAME} • {BRAND_NAME}")
        try:
            await channel.send(embed=embed)
        except discord.HTTPException as exc:
            return await interaction.response.send_message(embed=error_embed("Send Failed", f"I couldn't send the embed to {channel.mention}. ({exc})"), ephemeral=True)
        await interaction.response.send_message(embed=success_embed("Embed Sent", f"Your custom embed was sent to {channel.mention}."), ephemeral=True)

    @app_commands.command(name="announce", description="Send an announcement (admin).")
    @app_commands.describe(channel="Channel to announce in", message="Announcement message", mention_everyone="Mention @everyone? (default no)")
    @guild_only()
    @is_admin()
    @app_commands.checks.bot_has_permissions(send_messages=True, embed_links=True)
    @app_commands.checks.cooldown(2, 15.0, key=lambda i: (i.guild_id, i.user.id))
    async def announce(self, interaction: discord.Interaction, channel: discord.TextChannel, message: app_commands.Range[str, 1, 4000], mention_everyone: bool = False):
        assert interaction.guild and isinstance(interaction.user, discord.Member)
        perms = channel.permissions_for(interaction.guild.me)
        if not (perms.send_messages and perms.embed_links):
            return await interaction.response.send_message(embed=error_embed("Missing Channel Permissions", f"I need Send Messages + Embed Links in {channel.mention}."), ephemeral=True)
        embed = base_embed("📢  Announcement", message)
        embed.add_field(name="📣 From", value=interaction.user.mention, inline=True)
        embed.add_field(name="🏠 Server", value=interaction.guild.name if interaction.guild else SERVER_NAME, inline=True)
        if interaction.guild and interaction.guild.icon:
            embed.set_thumbnail(url=interaction.guild.icon.url)
            embed.set_author(name=f"{interaction.guild.name} Announcement", icon_url=interaction.guild.icon.url)
        embed.set_footer(text=f"Announced by {interaction.user.display_name} • {SERVER_NAME}")
        content = "@everyone" if mention_everyone else None
        allowed = discord.AllowedMentions(everyone=mention_everyone, roles=False, users=True)
        try:
            await channel.send(content=content, embed=embed, allowed_mentions=allowed)
        except discord.HTTPException as exc:
            return await interaction.response.send_message(embed=error_embed("Send Failed", f"I couldn't post the announcement in {channel.mention}. ({exc})"), ephemeral=True)
        await interaction.response.send_message(embed=success_embed("Announcement Sent", f"Announcement posted in {channel.mention}."), ephemeral=True)


async def setup(bot: commands.Bot):
    await bot.add_cog(Utility(bot))
