# ᴘʀɪᴍᴇ ɢᴇɴᴇʀᴀᴛɪᴏɴ ᴀssɪsᴛᴀɴᴛ

A premium, production-ready Discord server management bot for **ᴘʀɪᴍᴇ ɢᴇɴᴇʀᴀᴛɪᴏɴ**.

Built with **Python 3.12+**, **discord.py 2.x**, and **SQLite (aiosqlite)**. Modular cogs, slash commands, and designed to run on a PC or free Python hosting.

---

## Features

- **Moderation**: ban, unban, kick, timeout/untimeout, warn/warnings/clearwarn, clear, slowmode, lock/unlock, nick, role add/remove, modstats, case logging, DM notifications.
- **Automod / Anti-Raid**: spam/flood, mention spam, repeated messages, invite/link filtering, bad-word filter, suspicious new-account alerts, mass-join (raid) alerts, whitelists, configurable actions.
- **Welcome & Farewell**: configurable channels/messages, placeholders (`{user} {username} {server} {member_count} {user_id}`), test commands.
- **Tickets**: button panel, private ticket channels, staff role, claim/close/reopen, add/remove, TXT transcripts, logs, duplicate-ticket prevention, persistent records.
- **Logging**: joins/leaves, edits/deletes, bans/unbans, timeouts, nick/role changes, channel/role create/update/delete, voice joins/leaves, ticket/mod actions.
- **Autoroles**: auto-assign roles on join (everyone/humans/bots), hierarchy checks.
- **Reaction/Button Roles**: button & select-menu panels, toggle behavior, persistent after restart.
- **Giveaways**: create/end/reroll/cancel/list, persistent button **and 🎉 reaction** entry, automatic offline-entry reconciliation on reconnect, auto-end recovery after restarts/outages, `/giveaway sync`.
- **Automatic Update Announcements**: `/updates channel` chooses one channel; after a new release is deployed the bot automatically posts embed notes with **Added / Improved / Fixed / Changed** sections — no mentions or pings, and no personal bot info. `/updates disable`, `/updates latest`, and `/updates status` included.
- **Auto Responses**: save a word or phrase with `/autorespons add` and the bot replies with your saved message whenever someone types it. Case-insensitive whole-word/phrase matching, one reply per message, no pings; `/autorespons remove` and `/autorespons list` manage saved replies.
- **Levels & XP**: XP per message with cooldown, random XP range, rank, leaderboard, level-up announcements, role rewards, disable per-channel.
- **Suggestions**: modal submission, upvote/downvote buttons, approve/deny/consider.
- **Utility**: ping, help, botinfo, serverinfo, userinfo, avatar, roleinfo, channelinfo, uptime, invite, poll, embed, announce.
- **Persistent Voice**: `/join` connects to your voice channel and stays until the PC shuts down; automatically rejoins after restarts, kicks, moves, or network/gateway outages. `/leave`, `/voice-status`, and `/voice-reconnect` included. Runs independently of the Discord desktop app.
- **Embed Style**: the main message is rendered large; supporting details stay small in fields and footer.
- **Self-Tests**: `/test` (owner only) runs safe checks on bot health, database, commands, embeds, permissions, voice, and cogs.
- **Server Management**: `/setup` guided menu, `/config view/reset`, per-feature config commands, `/serverstats`, `/backup-db`.

> This bot is configured to operate only in the **ᴘʀɪᴍᴇ ɢᴇɴᴇʀᴀᴛɪᴏɴ** server (guild ID `YOUR_GUILD_ID`).

---

## Project Structure

```text
PrimeGenerationAssistant/
│  main.py
│  config.py
│  CHANGELOG.json
│  requirements.txt
│  .env.example
│  .gitignore
│  README.md
│  HOW_TO_RUN.txt
│  START_BOT.bat
│  START_BOT_CONSOLE.bat
│  STOP_BOT.bat
│  RESTART_BOT.bat
│  INSTALL_AUTOSTART.bat
│  UNINSTALL_AUTOSTART.bat
│  OPEN_LOGS.bat
│  start_bot.ps1
│  stop_bot.ps1
│  install_autostart.ps1
│  uninstall_autostart.ps1
│
├─ database/
│  ├─ database.py
│  ├─ models.py
│  └─ backups/
├─ cogs/
├─ utils/
└─ assets/
```

---

## Windows Setup (Double-click)

1. Install **Python 3.12+** from https://www.python.org/downloads/windows/  
   (check **"Add Python to PATH"**)
2. Put the project folder somewhere permanent (example: `C:\PrimeGenerationAssistant`).
3. Create `.env` from `.env.example` and set your real values:
   ```env
   DISCORD_TOKEN=YOUR_BOT_TOKEN
   APP_ID=YOUR_BOT_APPLICATION_ID
   TEST_GUILD_ID=YOUR_GUILD_ID
   OWNER_ID=YOUR_DISCORD_USER_ID
   ```
4. Double-click `START_BOT.bat`.

### Run modes
- `START_BOT.bat` = runs in **background** (recommended). Logs in `logs\`.
- `START_BOT_CONSOLE.bat` = runs in a visible console window (debugging).
- `STOP_BOT.bat` = stops the background bot.
- `RESTART_BOT.bat` = restarts the bot.
- `OPEN_LOGS.bat` = opens `logs\bot.log`.

### Auto-start when PC starts
- Double-click `INSTALL_AUTOSTART.bat` (once).  
  This creates a Windows Scheduled Task (`PrimeGenerationAssistantBot`) that starts the bot ~20 seconds after you log in.
- Remove with `UNINSTALL_AUTOSTART.bat`.

### Always-alive watchdog
- Double-click `INSTALL_WATCHDOG.bat` (once).  
  A second Scheduled Task (`PrimeGenerationAssistantWatchdog`) checks every 2 minutes and silently restarts the bot if its process ever dies — no manual action needed.
- The bot also writes a heartbeat every 15 seconds (`logs\bot_heartbeat.txt`). If the Python process exists but is hung/unresponsive for ~2.5 minutes, the watchdog restarts it automatically.
- The starter already refuses to launch a duplicate, so this is safe alongside auto-start.
- The bot is a separate background Python process: **you do not need to open the Discord desktop app** for it to be online, handle VC, or run giveaways. Only this PC needs to be on and logged in.

> The bot runs only while your PC is on and you are logged in.

---

## Discord Developer Portal Setup

1. Open https://discord.com/developers/applications and select your app.
2. **Bot** tab:
   - Copy/reset token -> put in `.env` as `DISCORD_TOKEN`
   - Enable **SERVER MEMBERS INTENT**
   - Enable **MESSAGE CONTENT INTENT**
3. **OAuth2 > URL Generator**:
   - Scopes: `bot`, `applications.commands`
   - Permissions: Administrator (or the specific permissions you need)
4. Invite the bot to your server.

After the bot is online, run `/setup` and `/config view`.

---

## Slash Command Duplicate Fix

This bot is configured for a single server and syncs **guild commands** for instant availability.  
It also clears global commands on startup to prevent the common **duplicate command** issue (same command shown as global + guild).

If you ever see duplicates:
1. Run `/sync-commands` (owner only), or
2. Restart the bot with `RESTART_BOT.bat`.

---

## Persistent Voice Presence (`/join`)

1. Join any voice channel in ᴘʀɪᴍᴇ ɢᴇɴᴇʀᴀᴛɪᴏɴ.
2. Run `/join` (owner/admin only). The bot connects to **your current channel** and saves it as its home channel.
3. It **never leaves on its own** — no idle timer. It stays until this PC turns off, or until you run `/leave`.
4. Auto-rejoin is continuous: a background watchdog checks the connection every 10 seconds, retries with backoff, and reconnects after disconnects, moderator kicks, channel moves, PC sleep, restarts, or Discord network/gateway outages (including when Discord invalidates the gateway session).
5. `/voice-status` shows the saved channel, live connection health, voice ping, reconnect attempts and any last error.
6. `/voice-reconnect` forces a fresh reconnect to the saved channel if you ever want to reset it manually. `/leave` disconnects and turns auto-rejoin off.

Requires `PyNaCl` and `davey` (both are in `requirements.txt`; the starter installs them automatically). The saved channel is stored locally in `data/voice_state.json` (excluded from Git).

---

## Giveaways (Button + Reaction Entries)

1. Create with `/giveaway create` (or from PRIME CONTROL). Every giveaway message has an **Enter Giveaway** button **and** a 🎉 reaction on it.
2. Members can enter by clicking the button or reacting 🎉 — both record one entry per member (duplicates are ignored).
3. **Offline safety:** Discord does not deliver button clicks while the bot is offline, but reactions stay on the message. When the bot reconnects (or restarts, or resumes after an outage), it re-reads reactions on all active giveaways and adds every missed entry before drawing winners. A sync notice is posted in the giveaway channel when new offline entries are counted.
4. Expired giveaways are reconciled **before** winners are picked, so entries made while the bot was offline are officially counted. Transient Discord/network errors defer ending and retry automatically with backoff.
5. `/giveaway sync <message_id>` forces a manual reaction recount. `/giveaway end` also reconciles first. `/giveaway reroll` skips previous winners when other entries are available. `/giveaway list` shows entry counts.
6. While online, a periodic safety recount runs every 5 minutes and reaction add/remove events are tracked live (removing a reaction removes only a reaction-based entry, never a button entry).

---

## Automatic Update Announcements

1. Run `/updates channel channel:#your-channel` (Administrator or Manage Server required). That is the only setup needed. The bot saves the channel and posts the latest notes there once as confirmation.
2. Whenever the bot is updated, add the new release at the **top** of `CHANGELOG.json` with a new unique `version` and lists of `added`, `improved`, `fixed`, and/or `changed` items.
3. Restart/update the bot. On startup it posts any unseen release(s) automatically to the saved channel, then remembers the version so the same update is never posted twice.
4. Announcements are embeds only, send with mentions disabled (no pings), and contain no personal bot information.
5. Use `/updates latest` to preview the latest notes, `/updates status` to check the channel and version, and `/updates disable` to turn announcements off.

Example `CHANGELOG.json` entry (newest first):

```json
{
  "version": "1.0.1",
  "date": "2026-12-25",
  "title": "Small Update",
  "summary": "A quick summary shown at the top of the embed.",
  "added": ["Something new"],
  "improved": ["Something improved"],
  "fixed": ["Something fixed"],
  "changed": ["Something changed"]
}
```

---

## Auto Responses (`/autorespons`)

1. Run `/autorespons add trigger:<word or phrase> response:<message>` (Administrator or Manage Server required).
2. When any member types that word or phrase in the server, the bot replies with your saved message once.
3. Run `/autorespons add` again with the same trigger to update the reply, `/autorespons remove` to delete it, and `/autorespons list` to see every saved reply (first 20 shown).

Matching rules:
- Matching is **case-insensitive** and treats the trigger as a **whole word or phrase**. For example, trigger `hello` matches "Hello everyone!" but not "othello"; trigger `good morning` matches "Good   morning team".
- Only human members trigger replies (other bots and webhooks are ignored).
- Each message gets **one reply**: when several triggers match, the longest trigger wins.
- Replies never ping or mention anyone, even if the saved text contains `@everyone`, role, or user mentions.
- Saved triggers are limited to 100 characters and replies to 1,500 characters. Trigger whitespace is normalized and triggers are stored lowercase.

---

## Cloud Database (Turso) — data not on your PC

The bot supports a hosted SQLite-compatible database. When both variables are set, **all data lives in the cloud** and the local `bot.db` is not used:

```env
TURSO_DATABASE_URL=libsql://your-db-your-account.turso.io
TURSO_AUTH_TOKEN=your_auth_token
```

Setup:
1. Sign in at https://dashboard.turso.dev (free tier).
2. Create a database (any region). Name it e.g. `prime-assistant`.
3. Open the database → **Database Details** → copy the **URL**.
4. Create an auth token: `turso db tokens create prime-assistant` (or use the dashboard token button) and copy it.
5. Put both values in `.env`, then run `RESTART_BOT.bat`.
6. Startup log will say `Database connected to cloud: ...`.

The schema and tables are created automatically on first connection. No other changes are needed.

Switching back to local SQLite: clear both `TURSO_*` values in `.env` and restart.

### Backups

- Backups: `database/backups/` (cloud mode exports a local SQLite snapshot of the cloud data).
- Use `/backup-db` in Discord to create a backup.
- Local mode: stop bot, replace `database/bot.db` with a backup copy, start bot.
- Cloud mode: keep the snapshot file safely; restoring into the cloud is done by re-importing if ever needed.

---

## Free Hosting (No Credit Card)

Possible options (verify current terms/limits): **Pella.app**, **Bot-Hosting.net** free tier, or self-hosting on a PC/Raspberry Pi.
- Start command: `python main.py`
- Set env vars (`DISCORD_TOKEN`, `TEST_GUILD_ID`, `OWNER_ID`) in the host panel.
- Free plans may have RAM/storage/inactivity limits; keep backups.

---

## Troubleshooting

- **Bot doesn't start**: check `.env` token and `logs\bot.err.log`.
- **Privileged intent error**: enable Server Members + Message Content intents in Developer Portal.
- **Commands missing/duplicated**: restart bot or run `/sync-commands`.
- **Role/mod action fails**: check bot role position and permissions.
- **Automod not deleting**: enable `/automod toggle enabled:True` and ensure Manage Messages permission.

---

## GitHub (Auto-Push)

**Repo:** `<your GitHub repository URL>`

- `COMMIT_AND_PUSH.bat` — add all files, commit with a message, and push.
- `PUSH_NOW.bat` — push the current commit manually.
- A `post-commit` Git hook pushes automatically after **every** commit.
- GitHub credentials are stored in **Windows Credential Manager**, never in project files.
- On a new PC, run `INSTALL_GITHUB_AUTOPUSH.ps1 -Token "YOUR_TOKEN"` once to restore the hook + login.

Not tracked on purpose (security/runtime files): `.env` (bot token), `database/bot.db*`, `logs/`, `.venv/`, `__pycache__/`. Everything else is in the repo.

---

## Security

- Never commit/share `.env` or your token.
- If a token is leaked, reset it in the Developer Portal (or revoke the GitHub token) immediately.
- The GitHub PAT needs **Contents: Read and Write** on this repo to push.
