from __future__ import annotations

import os
from dataclasses import dataclass

from dotenv import load_dotenv

load_dotenv()


def _get_int(name: str, default: int | None = None) -> int | None:
    raw = os.getenv(name)
    if raw is None or raw.strip() == "":
        return default
    try:
        return int(raw)
    except ValueError:
        return default


@dataclass(slots=True)
class Settings:
    token: str
    test_guild_id: int | None
    owner_id: int | None
    bot_name: str
    default_color: int
    activity_text: str
    database_path: str = os.path.join("database", "bot.db")
    backup_dir: str = os.path.join("database", "backups")
    turso_url: str = ""
    turso_auth_token: str = ""

    @property
    def use_remote_db(self) -> bool:
        """True when a hosted libSQL/Turso database is configured."""
        return bool(self.turso_url.strip() and self.turso_auth_token.strip())


def load_settings() -> Settings:
    token = os.getenv("DISCORD_TOKEN", "").strip()
    if not token or token == "YOUR_DISCORD_BOT_TOKEN_HERE":
        # Allow boot for local scaffolding; main.py will raise a clear error when connecting.
        pass

    color_raw = os.getenv("DEFAULT_COLOR", "0x2B2D7F").strip()
    try:
        default_color = int(color_raw, 16) if color_raw.lower().startswith("0x") else int(color_raw)
    except ValueError:
        default_color = 0x2B2D7F

    return Settings(
        token=token,
        test_guild_id=_get_int("TEST_GUILD_ID"),
        owner_id=_get_int("OWNER_ID"),
        bot_name=os.getenv("BOT_NAME", "ᴘʀɪᴍᴇ ɢᴇɴᴇʀᴀᴛɪᴏɴ ᴀssɪsᴛᴀɴᴛ").strip(),
        default_color=default_color,
        activity_text=os.getenv("ACTIVITY_TEXT", "Watching ᴘʀɪᴍᴇ ɢᴇɴᴇʀᴀᴛɪᴏɴ").strip(),
        turso_url=(os.getenv("TURSO_DATABASE_URL") or os.getenv("LIBSQL_URL") or "").strip(),
        turso_auth_token=(os.getenv("TURSO_AUTH_TOKEN") or os.getenv("LIBSQL_AUTH_TOKEN") or "").strip(),
    )


settings = load_settings()
BRAND_NAME = "ᴘʀɪᴍᴇ ɢᴇɴᴇʀᴀᴛɪᴏɴ ᴀssɪsᴛᴀɴᴛ"
SERVER_NAME = "ᴘʀɪᴍᴇ ɢᴇɴᴇʀᴀᴛɪᴏɴ"
APP_ID = _get_int("APP_ID") or _get_int("DISCORD_CLIENT_ID") or 0
ALLOWED_GUILD_ID = _get_int("ALLOWED_GUILD_ID") or settings.test_guild_id
