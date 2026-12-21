# PRIME CONTROL

Private owner-only web dashboard for **ᴘʀɪᴍᴇ ɢᴇɴᴇʀᴀᴛɪᴏɴ ᴀssɪsᴛᴀɴᴛ**.

## What this contains
- `backend/` — FastAPI backend + Discord OAuth2 + Discord REST actions + shared SQLite DB access.
- `frontend/` — React (Vite) dashboard UI (GitHub Pages-ready build).
- Existing bot remains in root (`main.py`, `cogs/`, `database/`).

## Important architecture notes
- GitHub Pages hosts only the frontend (static). It cannot run Python.
- The backend must run separately on a Python host with HTTPS.
- The backend uses the **same SQLite database** as the bot (`database/bot.db` by default).
- The dashboard is **owner-only** (Discord OAuth2 + `OWNER_DISCORD_ID` check server-side).
- The backend uses Discord **bot token + REST API** for server actions (no user token for admin actions).

## Quick local run (Windows)
1. Install backend deps (in venv):
   - `\.venv\Scripts\python.exe -m pip install -r backend/requirements.txt`
2. Create `backend/.env` from `backend/.env.example` and fill:
   - `DISCORD_TOKEN` (already in root .env can be reused)
   - `DISCORD_CLIENT_SECRET`
   - `OWNER_DISCORD_ID=YOUR_DISCORD_USER_ID`
   - `FRONTEND_URL=http://localhost:5173`
   - `BACKEND_URL=http://localhost:8000`
   - `SESSION_SECRET` (long random string)
3. Run backend:
   - `\.venv\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 8000`
4. Run frontend:
   - `cd frontend`
   - `npm install`
   - `npm run dev`
5. Open `http://localhost:5173`

## Discord Developer Portal setup
- OAuth2 Redirect URL must exactly match `DISCORD_REDIRECT_URI` (e.g. `http://localhost:8000/auth/callback`).
- Enable scopes used by dashboard login: `identify`, `guilds`.
- For bot/server actions keep bot installed in your server with needed permissions.

## Security
- Never put bot token or client secret in frontend.
- Backend validates owner + guild + bot installation server-side.
- OAuth state is validated; sessions are signed/expiring; CSRF header required for mutations.

## Status
This is a working foundation (auth, server selection, overview, shared settings, members/moderation/roles/announcements real actions). Extend pages/endpoints to cover every module in the same pattern.
