from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

# Load root .env first, then backend/.env (backend can override for web-specific vars)
ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")
load_dotenv(Path(__file__).resolve().parent / ".env", override=False)


def _get_int(name: str, default: int | None = None) -> int | None:
    raw = os.getenv(name)
    if raw is None or raw.strip() == "":
        return default
    try:
        return int(raw)
    except ValueError:
        return default


@dataclass(slots=True)
class WebSettings:
    discord_client_id: str
    discord_client_secret: str
    discord_redirect_uri: str
    owner_discord_id: int
    frontend_url: str
    backend_url: str
    database_path: str
    session_secret: str
    cookie_secure: bool
    app_id: int
    test_guild_id: int | None

    @property
    def allowed_guild_id(self) -> int | None:
        # The existing bot is single-server by design.
        return self.test_guild_id


def load_web_settings() -> WebSettings:
    client_id = (os.getenv("DISCORD_CLIENT_ID") or os.getenv("APP_ID") or "").strip()
    client_secret = (os.getenv("DISCORD_CLIENT_SECRET") or "").strip()
    redirect_uri = (os.getenv("DISCORD_REDIRECT_URI") or "http://localhost:8000/auth/callback").strip()
    owner_id = _get_int("OWNER_DISCORD_ID") or _get_int("OWNER_ID") or 0
    frontend = (os.getenv("FRONTEND_URL") or "http://localhost:5173").strip().rstrip("/")
    backend = (os.getenv("BACKEND_URL") or "http://localhost:8000").strip().rstrip("/")
    db_path = (os.getenv("DATABASE_PATH") or os.path.join("database", "bot.db")).strip()
    # Resolve relative DB path from repo root so backend/bot share the same file.
    dbp = Path(db_path)
    if not dbp.is_absolute():
        db_path = str((ROOT / dbp).resolve())
    secret = (os.getenv("SESSION_SECRET") or "").strip() or "CHANGE_ME_TO_A_LONG_RANDOM_SECRET"
    secure = (os.getenv("COOKIE_SECURE") or "false").strip().lower() in {"1", "true", "yes"}
    return WebSettings(
        discord_client_id=client_id,
        discord_client_secret=client_secret,
        discord_redirect_uri=redirect_uri,
        owner_discord_id=owner_id,
        frontend_url=frontend,
        backend_url=backend,
        database_path=db_path,
        session_secret=secret,
        cookie_secure=secure,
        app_id=int(client_id) if client_id.isdigit() else 0,
        test_guild_id=_get_int("ALLOWED_GUILD_ID") or _get_int("TEST_GUILD_ID"),
    )


web_settings = load_web_settings()
