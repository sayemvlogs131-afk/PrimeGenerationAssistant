# PRIME CONTROL Setup (Windows)

## 1) Backend
1. Open PowerShell in the project folder.
2. Install deps:
   `.\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt`
3. Copy `backend\.env.example` to `backend\.env` and set:
   - `DISCORD_CLIENT_SECRET` (from Discord Developer Portal > OAuth2)
   - `DISCORD_REDIRECT_URI=http://localhost:8000/auth/callback`
   - `OWNER_DISCORD_ID=YOUR_DISCORD_USER_ID`
   - `FRONTEND_URL=http://localhost:5173`
   - `BACKEND_URL=http://localhost:8000`
   - `SESSION_SECRET` = long random value
4. Start backend:
   `backend\run_backend.bat`

## 2) Frontend
1. `cd frontend`
2. `npm install`
3. Copy `.env.example` to `.env` if needed
4. `npm run dev`
5. Open `http://localhost:5173`

## 3) Discord Developer Portal
- OAuth2 Redirect: add `http://localhost:8000/auth/callback`
- Scopes for login: `identify`, `guilds`
- Bot must already be in your server.

## 4) Production (GitHub Pages + backend host)
- Frontend: GitHub Pages (static) — set `VITE_API_BASE` to your backend HTTPS URL.
- Backend: host FastAPI on a Python service with HTTPS (Render/Fly/Railway self-hosted/etc. with free tier as available). GitHub Pages cannot run Python.
- Set backend env `FRONTEND_URL` to your exact GitHub Pages origin for CORS/cookies.
- Use HTTPS and `COOKIE_SECURE=true` in production.
