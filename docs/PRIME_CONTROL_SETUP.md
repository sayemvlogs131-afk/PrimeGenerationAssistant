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

### Option A: Tailscale Funnel on this PC (no cloud host)
Runs PRIME CONTROL on the same PC as the bot and uses the same local `database/bot.db` — no cloud database migration.
1. Install Tailscale on the PC, sign in, and enable **Funnel** for the machine (`tailscale funnel --bg 8000` prints an enable link if Funnel is off on the tailnet).
2. Create `backend/.env` from `backend/.env.example` and set:
   - `DISCORD_CLIENT_ID`, `OWNER_DISCORD_ID`, `TEST_GUILD_ID` (can reuse root `.env` values)
   - `DISCORD_CLIENT_SECRET` from Discord Developer Portal → OAuth2
   - `DISCORD_REDIRECT_URI=https://<machine>.<tailnet>.ts.net/auth/callback`
   - `BACKEND_URL=https://<machine>.<tailnet>.ts.net`
   - `FRONTEND_URL=https://<github-user>.github.io/<repo>` (include the repo path for project Pages)
   - `DATABASE_PATH=database/bot.db`
   - `SESSION_SECRET` = long random string
   - `COOKIE_SECURE=true`, `COOKIE_SAMESITE=none`
3. Add `https://<machine>.<tailnet>.ts.net/auth/callback` under OAuth2 → Redirects in the Discord Developer Portal.
4. Start the backend and keep it running:
   - `powershell -NoProfile -ExecutionPolicy Bypass -File .\start_backend.ps1`
   - `powershell -NoProfile -ExecutionPolicy Bypass -File .\INSTALL_BACKEND_WATCHDOG.ps1` (checks every 2 minutes and restarts it if down)
   - Stop it with `powershell -NoProfile -ExecutionPolicy Bypass -File .\stop_backend.ps1`
5. Point Tailscale Funnel at port 8000: `tailscale funnel --bg 8000` (persists across reboots while Tailscale is running).
6. Verify `https://<machine>.<tailnet>.ts.net/health` returns `{"ok": true, ...}`.
7. In the GitHub repo: enable **Pages → Source: GitHub Actions**, set Actions variable `PRIME_CONTROL_API_BASE=https://<machine>.<tailnet>.ts.net` (optional if workflow fallback is already right), then run the “Deploy PRIME CONTROL Frontend” workflow.

Note: the PC and Tailscale must stay on while you use PRIME CONTROL from the web.
Persistent login: the owner session is stored in the shared DB and the signed cookie lasts up to 1 year (refreshed while the dashboard is used), so you stay logged in across browser closes, backend restarts and PC reboots. Use the **Logout** button in the top bar or sidebar to revoke it.

### Option B: Cloud backend (HTTPS Python host)
The backend cannot run on GitHub Pages. Deploy it to any Python host (Fly.io, Render, Railway, VPS, etc.) and set:
- `DISCORD_TOKEN` (bot token)
- `DISCORD_CLIENT_ID`, `DISCORD_CLIENT_SECRET`
- `DISCORD_REDIRECT_URI=https://<backend-host>/auth/callback`
- `OWNER_DISCORD_ID`, `TEST_GUILD_ID`
- `FRONTEND_URL=https://<frontend-base>` (exact origin, or include `/repo` for GitHub Pages project sites; CORS uses the origin automatically)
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
