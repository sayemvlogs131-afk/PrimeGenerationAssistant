from __future__ import annotations

import logging
import os
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from backend.api import auth as auth_api
from backend.api import dashboard as dashboard_api
from backend.api import data as data_api
from backend.api import members as members_api
from backend.api import messages as messages_api
from backend.api import meta as meta_api
from backend.api import moderation as moderation_api
from backend.api import roles as roles_api
from backend.api import servers as servers_api
from backend.api import settings as settings_api
from backend.config import web_settings
from backend.security.sessions import SessionStore
from backend.security.utils import RateLimiter
import backend.services.bot_runtime as bot_runtime
from backend.services.bot_runtime import RuntimeState
from backend.services.discord_api import DiscordREST
from config import settings as bot_settings

logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO").upper(), format="[%(asctime)s] [%(levelname)s] %(name)s: %(message)s")
log = logging.getLogger("prime-control")


@asynccontextmanager
async def lifespan(app: FastAPI):
    from database.database import Database
    db = Database(bot_settings.database_path, remote_url=bot_settings.turso_url, auth_token=bot_settings.turso_auth_token)
    await db.init()
    st = RuntimeState(db)
    bot_runtime.state = st

    app.state.db = db
    app.state.runtime = st
    app.state.sessions = SessionStore(web_settings.session_secret)
    app.state.oauth_states = {}
    app.state.login_limiter = RateLimiter(10, 60)
    app.state.api_limiter = RateLimiter(120, 60)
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
        import asyncio
        while True:
            await asyncio.sleep(300)
            app.state.sessions.cleanup()
            now = time.time()
            expired = [k for k, v in app.state.oauth_states.items() if now - v > 600]
            for k in expired:
                app.state.oauth_states.pop(k, None)
    import asyncio
    cleanup_task = asyncio.create_task(cleanup_loop(), name="session-cleanup")

    yield

    cleanup_task.cancel()
    await app.state.discord.close()
    await db.close()


app = FastAPI(title="PRIME CONTROL API", version="1.0.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[web_settings.frontend_url, "http://localhost:5173", "http://127.0.0.1:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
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
