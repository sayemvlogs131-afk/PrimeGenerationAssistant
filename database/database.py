from __future__ import annotations

import asyncio
import json
import os
import re
from datetime import UTC, datetime
from typing import Any

import aiosqlite

try:
    import turso_serverless
except ImportError:  # pragma: no cover - dependency listed in requirements.txt
    turso_serverless = None  # type: ignore[assignment]

SCHEMA_STATEMENTS = [
    """
    CREATE TABLE IF NOT EXISTS guild_settings (
        guild_id INTEGER PRIMARY KEY,
        welcome_enabled INTEGER DEFAULT 0,
        welcome_channel_id INTEGER,
        welcome_message TEXT,
        farewell_enabled INTEGER DEFAULT 0,
        farewell_channel_id INTEGER,
        farewell_message TEXT,
        log_channel_id INTEGER,
        modlog_channel_id INTEGER,
        message_log_channel_id INTEGER,
        member_log_channel_id INTEGER,
        server_log_channel_id INTEGER,
        ticket_category_id INTEGER,
        ticket_log_channel_id INTEGER,
        ticket_staff_role_id INTEGER,
        ticket_panel_message_id INTEGER,
        ticket_panel_channel_id INTEGER,
        ticket_counter INTEGER DEFAULT 0,
        ticket_transcript_channel_id INTEGER,
        autorole_enabled INTEGER DEFAULT 0,
        level_enabled INTEGER DEFAULT 1,
        level_announce_channel_id INTEGER,
        level_cooldown_seconds INTEGER DEFAULT 60,
        level_min_xp INTEGER DEFAULT 15,
        level_max_xp INTEGER DEFAULT 25,
        suggest_channel_id INTEGER,
        automod_enabled INTEGER DEFAULT 0,
        automod_spam_enabled INTEGER DEFAULT 1,
        automod_mentions_enabled INTEGER DEFAULT 1,
        automod_invites_enabled INTEGER DEFAULT 1,
        automod_links_enabled INTEGER DEFAULT 0,
        automod_badwords_enabled INTEGER DEFAULT 1,
        automod_caps_enabled INTEGER DEFAULT 0,
        automod_duplicate_enabled INTEGER DEFAULT 1,
        automod_mention_limit INTEGER DEFAULT 5,
        automod_spam_messages INTEGER DEFAULT 5,
        automod_spam_seconds INTEGER DEFAULT 7,
        automod_duplicate_messages INTEGER DEFAULT 3,
        automod_action TEXT DEFAULT 'warn',
        raid_protection_enabled INTEGER DEFAULT 0,
        update_channel_id INTEGER,
        update_last_version TEXT,
        created_at TEXT,
        updated_at TEXT
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS warnings (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        guild_id INTEGER NOT NULL,
        user_id INTEGER NOT NULL,
        moderator_id INTEGER NOT NULL,
        reason TEXT,
        created_at TEXT NOT NULL,
        active INTEGER DEFAULT 1
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS mod_cases (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        guild_id INTEGER NOT NULL,
        user_id INTEGER,
        moderator_id INTEGER,
        action TEXT NOT NULL,
        reason TEXT,
        created_at TEXT NOT NULL,
        extra TEXT
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS tickets (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        guild_id INTEGER NOT NULL,
        channel_id INTEGER UNIQUE,
        owner_id INTEGER NOT NULL,
        ticket_number INTEGER NOT NULL,
        status TEXT NOT NULL DEFAULT 'open',
        claimed_by INTEGER,
        created_at TEXT NOT NULL,
        closed_at TEXT,
        topic TEXT
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS ticket_members (
        ticket_id INTEGER NOT NULL,
        user_id INTEGER NOT NULL,
        PRIMARY KEY(ticket_id, user_id)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS giveaways (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        guild_id INTEGER NOT NULL,
        channel_id INTEGER NOT NULL,
        message_id INTEGER UNIQUE,
        host_id INTEGER NOT NULL,
        prize TEXT NOT NULL,
        winners_count INTEGER NOT NULL,
        ends_at TEXT NOT NULL,
        ended INTEGER DEFAULT 0,
        created_at TEXT NOT NULL,
        winner_ids TEXT,
        ended_at TEXT
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS giveaway_entries (
        giveaway_id INTEGER NOT NULL,
        user_id INTEGER NOT NULL,
        source TEXT DEFAULT 'button',
        entered_at TEXT,
        PRIMARY KEY(giveaway_id, user_id)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS levels (
        guild_id INTEGER NOT NULL,
        user_id INTEGER NOT NULL,
        xp INTEGER NOT NULL DEFAULT 0,
        level INTEGER NOT NULL DEFAULT 0,
        last_xp_at TEXT,
        PRIMARY KEY(guild_id, user_id)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS level_rewards (
        guild_id INTEGER NOT NULL,
        level INTEGER NOT NULL,
        role_id INTEGER NOT NULL,
        PRIMARY KEY(guild_id, level, role_id)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS level_disabled_channels (
        guild_id INTEGER NOT NULL,
        channel_id INTEGER NOT NULL,
        PRIMARY KEY(guild_id, channel_id)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS level_disabled_roles (
        guild_id INTEGER NOT NULL,
        role_id INTEGER NOT NULL,
        PRIMARY KEY(guild_id, role_id)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS suggestions (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        guild_id INTEGER NOT NULL,
        channel_id INTEGER NOT NULL,
        message_id INTEGER UNIQUE,
        author_id INTEGER NOT NULL,
        content TEXT NOT NULL,
        status TEXT NOT NULL DEFAULT 'pending',
        reason TEXT,
        created_at TEXT NOT NULL,
        reviewed_by INTEGER,
        reviewed_at TEXT
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS suggestion_votes (
        suggestion_id INTEGER NOT NULL,
        user_id INTEGER NOT NULL,
        vote INTEGER NOT NULL,
        PRIMARY KEY(suggestion_id, user_id)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS autoroles (
        guild_id INTEGER NOT NULL,
        role_id INTEGER NOT NULL,
        bot_only INTEGER DEFAULT 0,
        user_only INTEGER DEFAULT 0,
        PRIMARY KEY(guild_id, role_id, bot_only, user_only)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS reaction_roles (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        guild_id INTEGER NOT NULL,
        channel_id INTEGER NOT NULL,
        message_id INTEGER NOT NULL,
        role_id INTEGER NOT NULL,
        emoji TEXT,
        label TEXT,
        style TEXT,
        mode TEXT DEFAULT 'toggle',
        custom_id TEXT
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS automod_words (
        guild_id INTEGER NOT NULL,
        word TEXT NOT NULL,
        PRIMARY KEY(guild_id, word)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS automod_whitelist_roles (
        guild_id INTEGER NOT NULL,
        role_id INTEGER NOT NULL,
        PRIMARY KEY(guild_id, role_id)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS automod_whitelist_channels (
        guild_id INTEGER NOT NULL,
        channel_id INTEGER NOT NULL,
        PRIMARY KEY(guild_id, channel_id)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS auto_responses (
        guild_id INTEGER NOT NULL,
        trigger TEXT NOT NULL,
        response TEXT NOT NULL,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        PRIMARY KEY(guild_id, trigger)
    )
    """
]

TABLE_NAMES = [
    m.group(1)
    for stmt in SCHEMA_STATEMENTS
    if (m := re.search(r"CREATE TABLE IF NOT EXISTS (\w+)", stmt))
]

# Safe additive migrations for older DBs
MIGRATION_COLUMNS: dict[str, dict[str, str]] = {
    "guild_settings": {
        "farewell_enabled": "INTEGER DEFAULT 0",
        "farewell_channel_id": "INTEGER",
        "farewell_message": "TEXT",
        "modlog_channel_id": "INTEGER",
        "message_log_channel_id": "INTEGER",
        "member_log_channel_id": "INTEGER",
        "server_log_channel_id": "INTEGER",
        "ticket_transcript_channel_id": "INTEGER",
        "level_announce_channel_id": "INTEGER",
        "level_cooldown_seconds": "INTEGER DEFAULT 60",
        "level_min_xp": "INTEGER DEFAULT 15",
        "level_max_xp": "INTEGER DEFAULT 25",
        "suggest_channel_id": "INTEGER",
        "automod_enabled": "INTEGER DEFAULT 0",
        "automod_spam_enabled": "INTEGER DEFAULT 1",
        "automod_mentions_enabled": "INTEGER DEFAULT 1",
        "automod_invites_enabled": "INTEGER DEFAULT 1",
        "automod_links_enabled": "INTEGER DEFAULT 0",
        "automod_badwords_enabled": "INTEGER DEFAULT 1",
        "automod_caps_enabled": "INTEGER DEFAULT 0",
        "automod_duplicate_enabled": "INTEGER DEFAULT 1",
        "automod_mention_limit": "INTEGER DEFAULT 5",
        "automod_spam_messages": "INTEGER DEFAULT 5",
        "automod_spam_seconds": "INTEGER DEFAULT 7",
        "automod_duplicate_messages": "INTEGER DEFAULT 3",
        "automod_action": "TEXT DEFAULT 'warn'",
        "raid_protection_enabled": "INTEGER DEFAULT 0",
        "update_channel_id": "INTEGER",
        "update_last_version": "TEXT",
        "created_at": "TEXT",
        "updated_at": "TEXT",
    },
    "giveaways": {
        "winner_ids": "TEXT",
        "ended_at": "TEXT",
    },
    "giveaway_entries": {
        "source": "TEXT DEFAULT 'button'",
        "entered_at": "TEXT",
    },
}


def utcnow_iso() -> str:
    return datetime.now(UTC).isoformat()


class Database:
    def __init__(self, path: str, remote_url: str = "", auth_token: str = ""):
        self.path = path
        self.remote_url = remote_url.strip()
        self.auth_token = auth_token.strip()
        self.use_remote = bool(self.remote_url and self.auth_token)
        self.conn: Any | None = None
        self._lock = asyncio.Lock()

    @property
    def backend(self) -> str:
        return "Turso/libSQL (cloud)" if self.use_remote else "SQLite (local)"

    async def connect(self) -> None:
        if self.use_remote:
            if turso_serverless is None:
                raise RuntimeError(
                    "turso_serverless is not installed. Run: pip install -r requirements.txt"
                )
            self.conn = turso_serverless.connect(
                self.remote_url, auth_token=self.auth_token
            )
            self.conn.row_factory = turso_serverless.Row
            return

        os.makedirs(os.path.dirname(self.path) or ".", exist_ok=True)
        self.conn = await aiosqlite.connect(self.path)
        self.conn.row_factory = aiosqlite.Row
        await self.conn.execute("PRAGMA journal_mode=WAL;")
        await self.conn.execute("PRAGMA foreign_keys=ON;")
        await self.conn.execute("PRAGMA synchronous=NORMAL;")
        await self.conn.commit()

    async def _commit(self) -> None:
        assert self.conn
        if self.use_remote:
            await asyncio.to_thread(self.conn.commit)
        else:
            await self.conn.commit()

    async def close(self) -> None:
        if self.conn:
            if self.use_remote:
                await asyncio.to_thread(self.conn.close)
            else:
                await self.conn.close()
            self.conn = None

    async def init(self) -> None:
        if not self.conn:
            await self.connect()
        assert self.conn
        async with self._lock:
            for stmt in SCHEMA_STATEMENTS:
                if self.use_remote:
                    await asyncio.to_thread(self.conn.execute, stmt)
                else:
                    await self.conn.execute(stmt)
            await self._apply_migrations()
            await self._commit()

    async def _apply_migrations(self) -> None:
        assert self.conn
        for table, columns in MIGRATION_COLUMNS.items():
            existing: set[str] = set()
            if self.use_remote:
                cur = await asyncio.to_thread(
                    self.conn.execute, f"SELECT name FROM pragma_table_info('{table}')"
                )
                for row in await asyncio.to_thread(cur.fetchall):
                    existing.add(row["name"])
            else:
                async with self.conn.execute(f"PRAGMA table_info({table})") as cur:
                    async for row in cur:
                        existing.add(row["name"])
            for col, ddl in columns.items():
                if col not in existing:
                    if self.use_remote:
                        await asyncio.to_thread(
                            self.conn.execute,
                            f"ALTER TABLE {table} ADD COLUMN {col} {ddl}",
                        )
                    else:
                        await self.conn.execute(
                            f"ALTER TABLE {table} ADD COLUMN {col} {ddl}"
                        )

    async def execute(self, query: str, params: tuple[Any, ...] = ()) -> Any:
        assert self.conn
        async with self._lock:
            if self.use_remote:
                cur = await asyncio.to_thread(self.conn.execute, query, params)
                await asyncio.to_thread(self.conn.commit)
                return cur
            cur = await self.conn.execute(query, params)
            await self.conn.commit()
            return cur

    async def executemany(self, query: str, seq: list[tuple[Any, ...]]) -> None:
        assert self.conn
        async with self._lock:
            if self.use_remote:
                await asyncio.to_thread(self.conn.executemany, query, seq)
                await asyncio.to_thread(self.conn.commit)
            else:
                await self.conn.executemany(query, seq)
                await self.conn.commit()

    async def fetchone(self, query: str, params: tuple[Any, ...] = ()) -> Any | None:
        assert self.conn
        if self.use_remote:
            async with self._lock:
                cur = await asyncio.to_thread(self.conn.execute, query, params)
                return await asyncio.to_thread(cur.fetchone)
        async with self.conn.execute(query, params) as cur:
            return await cur.fetchone()

    async def fetchall(self, query: str, params: tuple[Any, ...] = ()) -> list[Any]:
        assert self.conn
        if self.use_remote:
            async with self._lock:
                cur = await asyncio.to_thread(self.conn.execute, query, params)
                return list(await asyncio.to_thread(cur.fetchall))
        async with self.conn.execute(query, params) as cur:
            rows = await cur.fetchall()
            return list(rows)

    # --------- Guild settings ---------
    async def ensure_guild(self, guild_id: int) -> None:
        now = utcnow_iso()
        await self.execute(
            "INSERT INTO guild_settings (guild_id, created_at, updated_at) VALUES (?, ?, ?) "
            "ON CONFLICT(guild_id) DO NOTHING",
            (guild_id, now, now),
        )

    async def get_guild_settings(self, guild_id: int) -> dict[str, Any]:
        await self.ensure_guild(guild_id)
        row = await self.fetchone("SELECT * FROM guild_settings WHERE guild_id = ?", (guild_id,))
        return dict(row) if row else {"guild_id": guild_id}

    async def set_guild_setting(self, guild_id: int, key: str, value: Any) -> None:
        await self.ensure_guild(guild_id)
        # whitelist keys to avoid SQL injection via column name
        allowed = {
            "welcome_enabled","welcome_channel_id","welcome_message","farewell_enabled","farewell_channel_id","farewell_message",
            "log_channel_id","modlog_channel_id","message_log_channel_id","member_log_channel_id","server_log_channel_id",
            "ticket_category_id","ticket_log_channel_id","ticket_staff_role_id","ticket_panel_message_id","ticket_panel_channel_id",
            "ticket_counter","ticket_transcript_channel_id","autorole_enabled","level_enabled","level_announce_channel_id",
            "level_cooldown_seconds","level_min_xp","level_max_xp","suggest_channel_id","automod_enabled","automod_spam_enabled",
            "automod_mentions_enabled","automod_invites_enabled","automod_links_enabled","automod_badwords_enabled","automod_caps_enabled",
            "automod_duplicate_enabled","automod_mention_limit","automod_spam_messages","automod_spam_seconds","automod_duplicate_messages",
            "automod_action","raid_protection_enabled","update_channel_id","update_last_version","updated_at"
        }
        if key not in allowed:
            raise ValueError(f"Invalid setting key: {key}")
        await self.execute(f"UPDATE guild_settings SET {key} = ?, updated_at = ? WHERE guild_id = ?", (value, utcnow_iso(), guild_id))

    async def inc_ticket_counter(self, guild_id: int) -> int:
        """Atomically increment and return the guild ticket counter.

        The whole read-modify-write happens under one lock acquisition so two
        users opening tickets at the same time cannot receive the same number.
        """
        now = utcnow_iso()
        assert self.conn
        ensure_sql = (
            "INSERT INTO guild_settings (guild_id, created_at, updated_at) VALUES (?, ?, ?) "
            "ON CONFLICT(guild_id) DO NOTHING"
        )
        update_sql = (
            "UPDATE guild_settings SET ticket_counter = COALESCE(ticket_counter, 0) + 1, updated_at = ? "
            "WHERE guild_id = ?"
        )
        read_sql = "SELECT ticket_counter FROM guild_settings WHERE guild_id = ?"
        async with self._lock:
            if self.use_remote:
                await asyncio.to_thread(self.conn.execute, ensure_sql, (guild_id, now, now))
                await asyncio.to_thread(self.conn.execute, update_sql, (now, guild_id))
                await asyncio.to_thread(self.conn.commit)
                cur = await asyncio.to_thread(self.conn.execute, read_sql, (guild_id,))
                row = await asyncio.to_thread(cur.fetchone)
            else:
                await self.conn.execute(ensure_sql, (guild_id, now, now))
                await self.conn.execute(update_sql, (now, guild_id))
                await self.conn.commit()
                async with self.conn.execute(read_sql, (guild_id,)) as cur:
                    row = await cur.fetchone()
        return int(row["ticket_counter"] or 0) if row else 1

    # --------- Moderation ---------
    async def add_mod_case(self, guild_id: int, user_id: int | None, moderator_id: int | None, action: str, reason: str | None, extra: dict[str, Any] | None = None) -> int:
        cur = await self.execute(
            "INSERT INTO mod_cases (guild_id, user_id, moderator_id, action, reason, created_at, extra) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (guild_id, user_id, moderator_id, action, reason, utcnow_iso(), json.dumps(extra) if extra else None),
        )
        return int(cur.lastrowid)

    async def add_warning(self, guild_id: int, user_id: int, moderator_id: int, reason: str | None) -> int:
        cur = await self.execute(
            "INSERT INTO warnings (guild_id, user_id, moderator_id, reason, created_at, active) VALUES (?, ?, ?, ?, ?, 1)",
            (guild_id, user_id, moderator_id, reason, utcnow_iso()),
        )
        await self.add_mod_case(guild_id, user_id, moderator_id, "warn", reason)
        return int(cur.lastrowid)

    async def get_warnings(self, guild_id: int, user_id: int) -> list[Any]:
        return await self.fetchall(
            "SELECT * FROM warnings WHERE guild_id = ? AND user_id = ? AND active = 1 ORDER BY id DESC",
            (guild_id, user_id),
        )

    async def clear_warning(self, guild_id: int, warning_id: int) -> bool:
        cur = await self.execute("UPDATE warnings SET active = 0 WHERE guild_id = ? AND id = ? AND active = 1", (guild_id, warning_id))
        return cur.rowcount > 0

    async def get_mod_stats(self, guild_id: int) -> list[Any]:
        return await self.fetchall(
            "SELECT action, COUNT(*) as count FROM mod_cases WHERE guild_id = ? GROUP BY action ORDER BY count DESC",
            (guild_id,),
        )

    # --------- Backups ---------
    async def backup(self, backup_dir: str) -> str:
        os.makedirs(backup_dir, exist_ok=True)
        ts = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
        dest = os.path.join(backup_dir, f"bot-backup-{ts}.db")
        if not self.conn:
            await self.connect()
        assert self.conn
        if self.use_remote:
            await self._export_remote_to(dest)
        else:
            # SQLite online backup API for consistency
            async with aiosqlite.connect(dest) as dest_conn:
                await self.conn.backup(dest_conn)
        # Keep only last 10 backups
        backups = sorted(
            os.path.join(backup_dir, f)
            for f in os.listdir(backup_dir)
            if f.endswith(".db")
        )
        for old in backups[:-10]:
            try:
                os.remove(old)
            except OSError:
                pass
        return dest

    async def _export_remote_to(self, dest: str) -> None:
        """Write a local SQLite snapshot of the cloud database.

        All source reads happen under a single lock acquisition so other bot
        operations cannot interleave writes between tables and produce a
        half-updated snapshot.  The destination schema is derived from the
        live source columns rather than a hard-coded DDL list so columns added
        by a future migration are preserved.
        """
        assert self.conn
        async with self._lock:
            snapshots: dict[str, tuple[list[str], list[Any]]] = {}
            for table in TABLE_NAMES:
                cur = await asyncio.to_thread(
                    self.conn.execute, f"SELECT * FROM {table}"
                )
                rows = list(await asyncio.to_thread(cur.fetchall))
                columns = list(rows[0].keys()) if rows else []
                if not columns:
                    info = await asyncio.to_thread(
                        self.conn.execute, f"PRAGMA table_info({table})"
                    )
                    columns = [
                        str(r[1])
                        for r in (await asyncio.to_thread(info.fetchall))
                    ]
                snapshots[table] = (columns, rows)

        async with aiosqlite.connect(dest) as out:
            for table, (columns, rows) in snapshots.items():
                if not columns:
                    continue
                definitions = ", ".join(f'"{c}"' for c in columns)
                await out.execute(f"CREATE TABLE IF NOT EXISTS {table} ({definitions})")
                if not rows:
                    continue
                placeholders = ", ".join("?" for _ in columns)
                col_sql = ", ".join(f'"{c}"' for c in columns)
                for row in rows:
                    values = [row[c] for c in columns]
                    await out.execute(
                        f"INSERT INTO {table} ({col_sql}) VALUES ({placeholders})",
                        values,
                    )
            await out.commit()
