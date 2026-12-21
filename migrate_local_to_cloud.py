"""One-time migration: copy the local SQLite database into the cloud database.

Usage:
1. Put TURSO_DATABASE_URL and TURSO_AUTH_TOKEN in .env.
2. Run: python migrate_local_to_cloud.py
3. Restart the bot with RESTART_BOT.bat.

Safe to run more than once (existing rows are replaced with the local copies).
"""

from __future__ import annotations

import asyncio

import aiosqlite

from config import settings
from database.database import TABLE_NAMES, Database


async def main() -> None:
    if not settings.use_remote_db:
        raise SystemExit(
            "TURSO_DATABASE_URL and TURSO_AUTH_TOKEN must be set in .env first."
        )

    local_path = settings.database_path
    cloud = Database(local_path, settings.turso_url, settings.turso_auth_token)
    await cloud.init()

    async with aiosqlite.connect(local_path) as source:
        source.row_factory = aiosqlite.Row
        for table in TABLE_NAMES:
            cursor = await source.execute(f"SELECT * FROM {table}")
            rows = await cursor.fetchall()
            if not rows:
                print(f"{table}: 0 rows (skipped)")
                continue
            columns = list(rows[0].keys())
            col_sql = ", ".join(columns)
            placeholders = ", ".join("?" for _ in columns)
            for row in rows:
                values = tuple(row[column] for column in columns)
                await cloud.execute(
                    f"INSERT OR REPLACE INTO {table} ({col_sql}) VALUES ({placeholders})",
                    values,
                )
            print(f"{table}: {len(rows)} rows migrated")

    await cloud.close()
    print("MIGRATION_DONE")


if __name__ == "__main__":
    asyncio.run(main())
