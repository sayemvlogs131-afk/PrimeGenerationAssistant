from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

from dotenv import load_dotenv

# Precedence: process environment > backend/.env > root .env. Backend-specific
# web settings win over the shared bot .env, while explicit environment
# variables always win over both files.
ROOT = Path(__file__).resolve().parents[1]
load_dotenv(Path(__file__).resolve().parent / ".env", override=False)
load_dotenv(ROOT / ".env", override=False)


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
    backup_dir: str
    session_secret: str
    cookie_secure: bool
    cookie_samesite: str
    app_id: int
    test_guild_id: int | None

    @property
    def allowed_guild_id(self) -> int | None:
        # The existing bot is single-server by design.
        return self.test_guild_id

    @property
    def frontend_origin(self) -> str:
        """Origin used for CORS (no path, even when the app is hosted under /repo)."""
        parts = urlsplit(self.frontend_url)
        if parts.scheme and parts.netloc:
            return f"{parts.scheme}://{parts.netloc}"
        return self.frontend_url


def load_web_settings() -> WebSettings:
    client_id = (os.getenv("DISCORD_CLIENT_ID") or os.getenv("APP_ID") or "").strip()
    client_secret = (os.getenv("DISCORD_CLIENT_SECRET") or "").strip()
    redirect_uri = (os.getenv("DISCORD_REDIRECT_URI") or "http://localhost:8000/auth/callback").strip()
    owner_id = _get_int("OWNER_DISCORD_ID") or _get_int("OWNER_ID") or 0
    frontend = (os.getenv("FRONTEND_URL") or "http://localhost:5173").strip().rstrip("/")
    backend = (os.getenv("BACKEND_URL") or "http://localhost:8000").strip().rstrip("/")
    db_path = (os.getenv("DATABASE_PATH") or os.path.join("database", "bot.db")).strip()
    # Resolve relative paths from repo root so backend/bot share the same file.
    dbp = Path(db_path)
    if not dbp.is_absolute():
        db_path = str((ROOT / dbp).resolve())
    backup_dir = (os.getenv("BACKUP_DIR") or os.path.join("database", "backups")).strip()
    bdir = Path(backup_dir)
    if not bdir.is_absolute():
        backup_dir = str((ROOT / bdir).resolve())
    secret = (os.getenv("SESSION_SECRET") or "").strip() or "CHANGE_ME_TO_A_LONG_RANDOM_SECRET"
    secure_raw = (os.getenv("COOKIE_SECURE") or "").strip().lower()
    if secure_raw:
        secure = secure_raw in {"1", "true", "yes"}
    else:
        # Default to Secure cookies whenever OAuth runs over HTTPS.
        secure = redirect_uri.startswith("https://")
    samesite = (os.getenv("COOKIE_SAMESITE") or "").strip().lower()
    if samesite not in {"lax", "strict", "none"}:
        # Cross-site deployments (GitHub Pages frontend + hosted backend) need None.
        samesite = "none" if secure else "lax"
    if samesite == "none":
        secure = True
    return WebSettings(
        discord_client_id=client_id,
        discord_client_secret=client_secret,
        discord_redirect_uri=redirect_uri,
        owner_discord_id=owner_id,
        frontend_url=frontend,
        backend_url=backend,
        database_path=db_path,
        backup_dir=backup_dir,
        session_secret=secret,
        cookie_secure=secure,
        cookie_samesite=samesite,
        app_id=int(client_id) if client_id.isdigit() else 0,
        test_guild_id=_get_int("ALLOWED_GUILD_ID") or _get_int("TEST_GUILD_ID"),
    )


web_settings = load_web_settings()
