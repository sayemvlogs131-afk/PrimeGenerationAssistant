# PRIME CONTROL Setup (Windows + Production)

## 1) Backend (local)
1. Open PowerShell in the project folder.
2. Install deps:
   `.\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt`
3. Copy `backend\.env.example` to `backend\.env` and set:
   - `DISCORD_CLIENT_ID` (Developer Portal > General Information)
   - `DISCORD_CLIENT_SECRET` (Developer Portal > OAuth2)
   - `DISCORD_REDIRECT_URI=http://localhost:8000/auth/callback`
   - `OWNER_DISCORD_ID=YOUR_DISCORD_USER_ID`
   - `TEST_GUILD_ID=YOUR_GUILD_ID` (the single managed server)
   - `FRONTEND_URL=http://localhost:5173`
   - `BACKEND_URL=http://localhost:8000`
   - `SESSION_SECRET` = long random value
   - `DATABASE_PATH=database/bot.db` (shared with the bot)
   - `COOKIE_SECURE=false` (local HTTP)
4. Start backend:
   `backend\run_backend.bat`
   (or `.\.venv\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 8000`)
5. Check `http://localhost:8000/health`.

## 2) Frontend (local)
1. `cd frontend`
2. `npm install`
3. Copy `.env.example` to `.env` (`VITE_API_BASE=http://localhost:8000`)
4. `npm run dev` (if PowerShell blocks npm, use `npm.cmd run dev`)
5. Open `http://localhost:5173`

## 3) Discord Developer Portal
- OAuth2 Redirects: add `http://localhost:8000/auth/callback` (and the production callback later).
- OAuth2 scopes used by login: `identify`, `guilds`.
- Bot must already be a member of the managed server.
- For sending announcements with your own name/avatar, give the bot **Manage Webhooks** and **Send Messages** in the channels where you use **Send as → My name & avatar**. This uses a channel webhook (official Discord API), not your user token; Discord shows it as a webhook message styled with your server display name and avatar.
- For "Add to My Apps" / user install, enable **User Install** in the bot's Installation settings (already advertised by the bot's global commands).

## 4) Production

### Backend (HTTPS Python host)
The backend cannot run on GitHub Pages. Deploy it to any Python host (Fly.io, Render, Railway, VPS, etc.) and set:
- `DISCORD_TOKEN` (bot token)
- `DISCORD_CLIENT_ID`, `DISCORD_CLIENT_SECRET`
- `DISCORD_REDIRECT_URI=https://<backend-host>/auth/callback`
- `OWNER_DISCORD_ID`, `TEST_GUILD_ID`
- `FRONTEND_URL=https://<frontend-origin>` (exact origin, e.g. `https://<user>.github.io`)
- `BACKEND_URL=https://<backend-host>`
- `SESSION_SECRET` = long random value
- `DATABASE_PATH` → persistent path to the shared DB (or `TURSO_DATABASE_URL` + `TURSO_AUTH_TOKEN` for libSQL)
- `COOKIE_SECURE=true`, `COOKIE_SAMESITE=none` (cross-site cookies need HTTPS + `SameSite=None`)

Add `https://<backend-host>/auth/callback` to Discord OAuth2 Redirects.

Note: the backend shares the SQLite database file with the bot. For cloud deployment either mount the same persistent volume/database file or migrate both bot and backend to Turso (`TURSO_DATABASE_URL`, `TURSO_AUTH_TOKEN`).

### Frontend (static host)
1. `cd frontend`
2. Create `.env` with `VITE_API_BASE=https://<backend-host>`.
3. Build:
   - Root/user page (`https://<user>.github.io`): `npm.cmd run build`
   - Project page (`https://<user>.github.io/<repo>/`): set `GITHUB_PAGES_BASE=/<repo>/` then build
4. Publish `frontend/dist` (GitHub Pages, Cloudflare Pages, Netlify, etc.).
   - GitHub Pages requires the repository to be **public**; for a private repo use another static host or make the repo public.
5. Open the frontend URL and sign in with the owner Discord account.

## 5) Verification
- Backend smoke test (local): run the smoke test script against `backend.main:app` with TestClient; expected 103+ passes.
- Frontend build: `npm.cmd run build` in `frontend`.
- Live check after deploy: log in as owner, select the server, confirm Overview loads live counts, then test one safe action (e.g. send a welcome test message) and confirm it appears in Discord.
- Security: rotate any token/secret that was ever pasted into chat or shared, and never commit `.env` files.
