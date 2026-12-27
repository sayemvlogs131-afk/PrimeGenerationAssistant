# PRIME CONTROL

Private owner-only web dashboard for **ᴘʀɪᴍᴇ ɢᴇɴᴇʀᴀᴛɪᴏɴ ᴀssɪsᴛᴀɴᴛ**.

## What this contains
- `backend/` — FastAPI backend: Discord OAuth2 login, owner check, Discord REST actions, guild-scoped DB access, SSE live refresh.
- `frontend/` — React + Vite dashboard UI (static build, GitHub Pages-ready, `HashRouter`).
- Existing bot remains in root (`main.py`, `cogs/`, `database/`); the dashboard reads/writes the **same SQLite database** (`database/bot.db` by default) and does **not** open a second Discord Gateway connection.

## Dashboard modules
| Page | What it does |
| --- | --- |
| Overview | Live bot status, member/role/channel counts, 14/30-day activity chart, module breakdown, quick links |
| Members | Search members, view roles/joined date, add/remove roles, view warnings & moderation history, clear active warning |
| Moderation | Warn, timeout, untimeout, kick, ban, unban with reason + optional message purge (1h/6h/24h/3d/7d) and case log |
| Roles | Create, edit (name, color, hoist, mentionable), delete roles; `@everyone`/managed roles protected in UI |
| Announcements | Send messages with optional `@everyone` and full embed builder (title, description, color, footer, images, up to 25 fields) with live Discord-style preview. Choose **Bot account** or **My name & avatar** (posts via a channel webhook styled with your server display name and avatar) |
| Utility | Custom polls (2–5 options), send saved welcome/farewell test messages, quick links |
| AutoMod | Manage banned words/phrases and AutoMod settings stored in the shared DB |
| Levels | XP leaderboard, level rewards, manual XP/level adjustments |
| Reaction Roles | Role panels and button/emoji mappings |
| Tickets | Ticket panels, settings, transcript view/handling |
| Suggestions | Suggestion list, status changes, owner approve/deny/delete, vote counts |
| Giveaways | Create/end/reroll giveaways, entries overview; posts button + 🎉 reaction, and end/reroll reconciles reaction entries (offline entries counted) |
| Settings | Guild-scoped bot settings (welcome/farewell, logs, modules, etc.) |
| Bot Config | Runtime connection status, application profile, global slash commands list |
| Database | DB stats, create/download backups, JSON export, JSON import (merge/replace with typed confirmation) |

## Architecture notes
- GitHub Pages hosts **only the static frontend**. It cannot run Python.
- The backend must run separately and be reachable over **HTTPS**. You can run it on your own PC with **Tailscale Funnel** (no cloud host, uses the same local DB as the bot) — see `docs/PRIME_CONTROL_SETUP.md` → “Option A: Tailscale Funnel on this PC”. The PC and Tailscale must stay on.
- Auth flow: Discord OAuth2 (`identify guilds`) → backend verifies `OWNER_DISCORD_ID` → server-side persistent session (stored in the shared DB, signed cookie valid up to 1 year and refreshed while you use the dashboard) → guild authorization checked on every request. Owner login survives browser closes, backend restarts and PC reboots without signing in again; **Logout** (top bar and sidebar) revokes the session everywhere. The browser never receives the bot token or client secret.
- Discord user token is used only for `/users/@me` and `/users/@me/guilds`; every admin action uses the **bot token + Discord REST**.
- Real-time refresh uses Server-Sent Events (`/events/{guild_id}/stream`) with polling fallback (`/events/{guild_id}/changes`).
- Mutations require the `X-CSRF-Token` header (returned by `/auth/me`).
- “Send as me” announcements use Discord’s official webhook API: the backend reuses (or creates) one webhook named `PRIME CONTROL Sender` per channel and posts with the logged-in member’s server display name and avatar. The bot needs **Manage Webhooks** and **Send Messages** in that channel. Discord displays these as webhook messages styled to look like you; they are **not** sent from your real account, no user token is ever used for sending, and webhook tokens are never returned to the browser.

## Quick local run (Windows)
1. Install backend deps in the repo venv:
   `.\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt`
2. Create `backend/.env` from `backend/.env.example` and set (see env table below).
3. Start backend (repo root):
   `backend\run_backend.bat`  (or `.\.venv\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 8000`)
4. Frontend:
   ```
   cd frontend
   npm install
   copy .env.example .env
   npm run dev
   ```
5. Open `http://localhost:5173`.

## Environment variables
Backend (`backend/.env`, never committed; root `.env` is loaded first for shared bot values):
| Variable | Purpose |
| --- | --- |
| `DISCORD_TOKEN` | Bot token (can live in root `.env`) |
| `DISCORD_CLIENT_ID` | Discord application/client ID (defaults to `APP_ID`) |
| `DISCORD_CLIENT_SECRET` | OAuth2 client secret from Developer Portal |
| `DISCORD_REDIRECT_URI` | Must exactly match the redirect added in Developer Portal |
| `OWNER_DISCORD_ID` | Your Discord user ID (falls back to `OWNER_ID`) |
| `TEST_GUILD_ID` / `ALLOWED_GUILD_ID` | The single server the dashboard may manage |
| `FRONTEND_URL` | Frontend base URL used for post-login redirects (include `/repo` for GitHub Pages project sites; its origin is used for CORS) |
| `BACKEND_URL` | Public backend base URL (used for links) |
| `DATABASE_PATH` | SQLite path, relative to repo root or absolute (default `database/bot.db`) |
| `BACKUP_DIR` | Backup output dir (default `database/backups`) |
| `SESSION_SECRET` | Long random string for signing sessions |
| `COOKIE_SECURE` | Optional bool; defaults to `true` when redirect URI is HTTPS |
| `COOKIE_SAMESITE` | Optional `lax`/`strict`/`none`; defaults to `none` for HTTPS, `lax` otherwise |
| `TURSO_DATABASE_URL` / `TURSO_AUTH_TOKEN` | Optional cloud DB via libSQL |

Frontend (`frontend/.env`, build-time):
| Variable | Purpose |
| --- | --- |
| `VITE_API_BASE` | Public backend base URL (no secrets) |

## Discord Developer Portal setup
- OAuth2 Redirect URL must exactly match `DISCORD_REDIRECT_URI`.
- Scopes: `identify`, `guilds`.
- Bot must be in the managed server with the permissions needed for the actions you use.
- For **Announcements → Send as → My name & avatar**, grant the bot **Manage Webhooks** and **Send Messages** in the target channel (or server-wide).

## Production deployment checklist
1. Deploy backend to an HTTPS Python host; set all backend env vars:
   - `DISCORD_CLIENT_SECRET`, `SESSION_SECRET`, `OWNER_DISCORD_ID`, `TEST_GUILD_ID`
   - `FRONTEND_URL=https://<your-pages-origin>` (exact origin, no trailing slash)
   - `BACKEND_URL=https://<your-backend-host>`
   - `DISCORD_REDIRECT_URI=https://<your-backend-host>/auth/callback`
   - `DATABASE_PATH` pointing to the shared DB (must be persistent storage; or use Turso)
   - `COOKIE_SECURE=true`, `COOKIE_SAMESITE=none` (needed for cross-site GitHub Pages frontend; requires HTTPS)
2. Add the production redirect URL in Discord Developer Portal.
3. Frontend: create `frontend/.env` with `VITE_API_BASE=https://<your-backend-host>`, run `npm.cmd run build`, publish `frontend/dist`.
   - For GitHub Pages project sites, build with `GITHUB_PAGES_BASE=/<repo-name>/`.
   - GitHub Pages requires the repo to be **public** (or use another static host for private repos).
4. Verify `GET https://<backend>/health` returns `{"ok": true, ...}`.

## Security notes
- Never commit `.env`, bot tokens, client secrets, session secrets, or database files.
- Owner check and guild authorization happen server-side on every request.
- OAuth `state` is validated and single-use/expiring; sessions are signed cookies backed by records in the shared DB; CSRF header required for mutations; rate limiting on login and API.
- Owner sessions do not store the Discord user OAuth token (which expires after ~7 days) and do not require it on later requests; the session record is removed on logout or after 1 year of inactivity.
- If a token or secret was ever pasted into chat or logs, rotate it in the Discord Developer Portal before deploying.

## Status
- Backend: 16 routers registered, OpenAPI covers all modules; smoke test passes 103/104 checks (the one miss is a path-traversal URL correctly rejected with 404 instead of the test's expected 400).
- Frontend: production build passes (`npm.cmd run build`); all 17 dashboard pages wired to the backend.
- Live OAuth/action testing requires `backend/.env` secrets and a deployed HTTPS backend.

See `docs/PRIME_CONTROL_SETUP.md` for the step-by-step setup guide.
