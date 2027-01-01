from __future__ import annotations

import asyncio
import logging
import os
import time
from contextlib import asynccontextmanager
from urllib.parse import urlsplit

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from backend.api import auth as auth_api
from backend.api import dashboard as dashboard_api
from backend.api import data as data_api
from backend.api import database as database_api
from backend.api import events as events_api
from backend.api import giveaways as giveaways_api
from backend.api import members as members_api
from backend.api import messages as messages_api
from backend.api import meta as meta_api
from backend.api import moderation as moderation_api
from backend.api import reaction_roles as reaction_roles_api
from backend.api import roles as roles_api
from backend.api import servers as servers_api
from backend.api import settings as settings_api
from backend.api import suggestions as suggestions_api
from backend.api import tickets as tickets_api
from backend.config import web_settings
from backend.security.sessions import SessionStore
from backend.security.utils import RateLimiter, client_ip
import backend.services.bot_runtime as bot_runtime
from backend.services.bot_runtime import RuntimeState
from backend.services.discord_api import DiscordREST
from config import settings as bot_settings

logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO").upper(),
    format="[%(asctime)s] [%(levelname)s] %(name)s: %(message)s",
)
log = logging.getLogger("prime-control")

NO_STORE_PREFIXES = (
    "/auth", "/servers", "/settings", "/dashboard", "/members", "/moderation",
    "/roles", "/messages", "/data", "/tickets", "/giveaways", "/suggestions",
    "/reaction-roles", "/database", "/meta", "/events",
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    from database.database import Database

    if (
        not web_settings.session_secret
        or web_settings.session_secret == "CHANGE_ME_TO_A_LONG_RANDOM_SECRET"
        or len(web_settings.session_secret) < 24
    ):
        raise RuntimeError("SESSION_SECRET must be set to a strong random value in backend/.env.")
    if not web_settings.owner_discord_id:
        raise RuntimeError("OWNER_DISCORD_ID must be configured; refusing to start without an owner account.")

    db = Database(web_settings.database_path, remote_url=bot_settings.turso_url, auth_token=bot_settings.turso_auth_token)
    await db.init()
    st = RuntimeState(db)
    bot_runtime.state = st

    app.state.db = db
    app.state.runtime = st
    # Session store is persisted in the shared DB so login survives restarts.
    app.state.sessions = SessionStore(web_settings.session_secret, db=db)
    await app.state.sessions.ensure_schema()
    app.state.guild_perm_cache = {}
    app.state.login_limiter = RateLimiter(10, 60)
    app.state.api_limiter = RateLimiter(300, 60)
    app.state.discord = DiscordREST(
        bot_token=bot_settings.token,
        client_id=web_settings.discord_client_id,
        client_secret=web_settings.discord_client_secret,
        redirect_uri=web_settings.discord_redirect_uri,
    )

    # Verify bot token / connectivity (REST). No second gateway connection.
    try:
        me = await app.state.discord.get_me()
        st.mark_connected(me)
        log.info("Connected to Discord as bot %s", me.get("username"))
    except Exception:
        log.exception("Bot token check failed; dashboard will start but bot actions may fail")

    async def cleanup_loop():
        while True:
            await asyncio.sleep(300)
            await app.state.sessions.cleanup()
            now = time.time()
            perm_cache = app.state.__dict__.get("guild_perm_cache")
            if isinstance(perm_cache, dict):
                stale = [k for k, v in perm_cache.items() if now - v[0] > 300]
                for k in stale:
                    perm_cache.pop(k, None)

    cleanup_task = asyncio.create_task(cleanup_loop(), name="session-cleanup")
    log.info("PRIME CONTROL backend ready (db=%s, frontend=%s)", db.backend, web_settings.frontend_url)

    yield

    cleanup_task.cancel()
    try:
        await cleanup_task
    except (asyncio.CancelledError, Exception):
        pass
    await app.state.discord.close()
    await db.close()


app = FastAPI(title="PRIME CONTROL API", version="1.1.0", lifespan=lifespan)


@app.middleware("http")
async def security_and_rate_limit(request: Request, call_next):
    path = request.url.path
    if path != "/health" and request.method != "OPTIONS":
        limiter = getattr(request.app.state, "api_limiter", None)
        if limiter is not None:
            try:
                limiter.check(client_ip(request))
            except HTTPException as exc:
                return JSONResponse({"detail": exc.detail}, status_code=exc.status_code)
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "no-referrer")
    response.headers.setdefault("Permissions-Policy", "geolocation=(), microphone=(), camera=()")
    if path.startswith(NO_STORE_PREFIXES):
        response.headers.setdefault("Cache-Control", "no-store")
    return response


def _cors_origins() -> list[str]:
    origins = [web_settings.frontend_origin]
    # Only allow local Vite preview origins when the dashboard itself is
    # configured for local development.
    host = urlsplit(web_settings.frontend_url).hostname
    if host in {"localhost", "127.0.0.1"}:
        for port in (5173, 4173):
            origins.append(f"http://localhost:{port}")
            origins.append(f"http://127.0.0.1:{port}")
    return list(dict.fromkeys(origins))


app.add_middleware(
    CORSMiddleware,
    allow_origins=_cors_origins(),
    allow_credentials=True,
    allow_methods=["GET", "POST", "PATCH", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "X-CSRF-Token"],
    max_age=600,
)


@app.get("/health")
async def health():
    st = getattr(app.state, "runtime", None)
    return {"ok": True, "service": "prime-control", "bot": st.status_payload() if st else {"connected": False}}


app.include_router(auth_api.router)
app.include_router(servers_api.router)
app.include_router(dashboard_api.router)
app.include_router(meta_api.router)
app.include_router(settings_api.router)
app.include_router(members_api.router)
app.include_router(moderation_api.router)
app.include_router(roles_api.router)
app.include_router(messages_api.router)
app.include_router(data_api.router)
app.include_router(tickets_api.router)
app.include_router(giveaways_api.router)
app.include_router(suggestions_api.router)
app.include_router(reaction_roles_api.router)
app.include_router(database_api.router)
app.include_router(events_api.router)
