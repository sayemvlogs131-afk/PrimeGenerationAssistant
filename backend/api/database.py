from __future__ import annotations

import logging
import os
import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse

from backend.api.settings import normalize_setting_value
from backend.config import web_settings
from backend.security.deps import require_csrf, require_owner
from backend.security.guild import get_authorized_guild
from backend.security.sessions import Session

router = APIRouter(prefix="/database", tags=["database"])
log = logging.getLogger("prime-control")

BACKUP_NAME_RE = re.compile(r"^bot-backup-\d{8}-\d{6}-\d{6}\.db$")
BACKUP_GLOB = "bot-backup-*.db"
MAX_IMPORT_ROWS = 100_000
MAX_TABLE_ROWS = 50_000

# Guild-scoped tables that can be exported / restored as JSON.
# Each entry: (table, guild filter SQL, columns, has_auto_id)
SIMPLE_GUILD_TABLES: list[tuple[str, str]] = [
    ("autoroles", "guild_id"),
    ("level_rewards", "guild_id"),
    ("level_disabled_channels", "guild_id"),
    ("level_disabled_roles", "guild_id"),
    ("automod_words", "guild_id"),
    ("automod_whitelist_roles", "guild_id"),
    ("automod_whitelist_channels", "guild_id"),
    ("auto_responses", "guild_id"),
]

ID_GUILD_TABLES: dict[str, list[str]] = {
    "warnings": ["id", "guild_id", "user_id", "moderator_id", "reason", "created_at", "active"],
    "mod_cases": ["id", "guild_id", "user_id", "moderator_id", "action", "reason", "created_at", "extra"],
    "tickets": ["id", "guild_id", "channel_id", "owner_id", "ticket_number", "status", "claimed_by", "created_at", "closed_at", "topic"],
    "giveaways": ["id", "guild_id", "channel_id", "message_id", "host_id", "prize", "winners_count", "ends_at", "ended", "created_at", "winner_ids", "ended_at"],
    "levels": ["guild_id", "user_id", "xp", "level", "last_xp_at"],
    "suggestions": ["id", "guild_id", "channel_id", "message_id", "author_id", "content", "status", "reason", "created_at", "reviewed_by", "reviewed_at"],
    "reaction_roles": ["id", "guild_id", "channel_id", "message_id", "role_id", "emoji", "label", "style", "mode", "custom_id"],
}
CHILD_TABLES: dict[str, tuple[str, str, list[str]]] = {
    # table: (parent join SQL returning guild_id, FK column, columns)
    "ticket_members": (
        "SELECT guild_id FROM tickets WHERE id = ticket_members.ticket_id",
        "ticket_id",
        ["ticket_id", "user_id"],
    ),
    "giveaway_entries": (
        "SELECT guild_id FROM giveaways WHERE id = giveaway_entries.giveaway_id",
        "giveaway_id",
        ["giveaway_id", "user_id", "source", "entered_at"],
    ),
    "suggestion_votes": (
        "SELECT guild_id FROM suggestions WHERE id = suggestion_votes.suggestion_id",
        "suggestion_id",
        ["suggestion_id", "user_id", "vote"],
    ),
}
CHILD_PARENT = {
    "ticket_members": ("tickets", "ticket_id"),
    "giveaway_entries": ("giveaways", "giveaway_id"),
    "suggestion_votes": ("suggestions", "suggestion_id"),
}
SETTINGS_COLUMNS = [
    "welcome_enabled", "welcome_channel_id", "welcome_message",
    "farewell_enabled", "farewell_channel_id", "farewell_message",
    "log_channel_id", "modlog_channel_id", "message_log_channel_id",
    "member_log_channel_id", "server_log_channel_id",
    "ticket_category_id", "ticket_log_channel_id", "ticket_staff_role_id",
    "ticket_panel_message_id", "ticket_panel_channel_id", "ticket_counter",
    "ticket_transcript_channel_id",
    "autorole_enabled", "level_enabled", "level_announce_channel_id",
    "level_cooldown_seconds", "level_min_xp", "level_max_xp", "suggest_channel_id",
    "automod_enabled", "automod_spam_enabled", "automod_mentions_enabled",
    "automod_invites_enabled", "automod_links_enabled", "automod_badwords_enabled",
    "automod_caps_enabled", "automod_duplicate_enabled", "automod_mention_limit",
    "automod_spam_messages", "automod_spam_seconds", "automod_duplicate_messages",
    "automod_action", "raid_protection_enabled",
    "update_channel_id", "update_last_version",
]
# "levels" has no single-column unique id; it is handled with the guild tables
# below (primary key is guild_id + user_id, so it is not listed as ID-keyed).
ID_KEYED_TABLES = {
    "warnings", "mod_cases", "tickets", "giveaways", "suggestions", "reaction_roles",
}
IMPORT_ORDER = [
    "guild_settings",
    "warnings",
    "mod_cases",
    "tickets",
    "ticket_members",
    "giveaways",
    "giveaway_entries",
    "levels",
    "level_rewards",
    "level_disabled_channels",
    "level_disabled_roles",
    "suggestions",
    "suggestion_votes",
    "autoroles",
    "reaction_roles",
    "automod_words",
    "automod_whitelist_roles",
    "automod_whitelist_channels",
    "auto_responses",
]
DELETE_ORDER = [
    "suggestion_votes",
    "ticket_members",
    "giveaway_entries",
    "suggestions",
    "tickets",
    "giveaways",
    "warnings",
    "mod_cases",
    "levels",
    "level_rewards",
    "level_disabled_channels",
    "level_disabled_roles",
    "autoroles",
    "reaction_roles",
    "automod_words",
    "automod_whitelist_roles",
    "automod_whitelist_channels",
    "auto_responses",
    "guild_settings",
]


def _json_safe_row(row: Any) -> dict[str, Any]:
    data = dict(row)
    for key, value in list(data.items()):
        if isinstance(value, (bytes, bytearray)):
            data[key] = value.decode("utf-8", errors="replace")
    return data


async def _export_snapshot(request: Request, guild_id: int) -> dict[str, Any]:
    db = request.app.state.db
    settings = await db.get_guild_settings(guild_id)
    tables: dict[str, list[dict[str, Any]]] = {
        "guild_settings": [
            {"guild_id": str(guild_id), **{k: settings.get(k) for k in SETTINGS_COLUMNS}}
        ]
    }
    for table, cols in ID_GUILD_TABLES.items():
        col_sql = ", ".join(cols)
        rows = await db.fetchall(
            f"SELECT {col_sql} FROM {table} WHERE guild_id=? ORDER BY rowid ASC", (guild_id,)
        )
        tables[table] = [_json_safe_row(r) for r in rows]
    for table, guild_filter in SIMPLE_GUILD_TABLES:
        rows = await db.fetchall(f"SELECT * FROM {table} WHERE {guild_filter}=?", (guild_id,))
        tables[table] = [_json_safe_row(r) for r in rows]
    for table, (_join_sql, fk, cols) in CHILD_TABLES.items():
        col_sql = ", ".join(cols)
        rows = await db.fetchall(
            f"SELECT {col_sql} FROM {table} WHERE {fk} IN (SELECT id FROM "
            f"{'tickets' if table == 'ticket_members' else 'giveaways' if table == 'giveaway_entries' else 'suggestions'} WHERE guild_id=?)",
            (guild_id,),
        )
        tables[table] = [_json_safe_row(r) for r in rows]
    return {
        "format": "prime-control-export",
        "version": 1,
        "guild_id": str(guild_id),
        "exported_at": datetime.now(UTC).isoformat(),
        "tables": tables,
    }


def _allowed_columns() -> dict[str, set[str]]:
    allowed: dict[str, set[str]] = {"guild_settings": set(SETTINGS_COLUMNS) | {"guild_id"}}
    for table, cols in ID_GUILD_TABLES.items():
        allowed[table] = set(cols)
    for table, guild_col in SIMPLE_GUILD_TABLES:
        # Pull actual columns from a conservative whitelist.
        known = {
            "autoroles": {"guild_id", "role_id", "bot_only", "user_only"},
            "level_rewards": {"guild_id", "level", "role_id"},
            "level_disabled_channels": {"guild_id", "channel_id"},
            "level_disabled_roles": {"guild_id", "role_id"},
            "automod_words": {"guild_id", "word"},
            "automod_whitelist_roles": {"guild_id", "role_id"},
            "automod_whitelist_channels": {"guild_id", "channel_id"},
            "auto_responses": {"guild_id", "trigger", "response", "created_at", "updated_at"},
        }
        allowed[table] = known[table]
    for table, (_join_sql, _fk, cols) in CHILD_TABLES.items():
        allowed[table] = set(cols)
    return allowed


ALLOWED_COLUMNS = _allowed_columns()
GUILD_SCOPED_SIMPLE = {t for t, _ in SIMPLE_GUILD_TABLES}


def _positive_int(value: Any, field: str) -> int:
    if isinstance(value, bool):
        raise HTTPException(status_code=400, detail=f"Invalid {field}")
    try:
        parsed = int(value)
    except Exception:
        raise HTTPException(status_code=400, detail=f"Invalid {field}")
    if parsed <= 0:
        raise HTTPException(status_code=400, detail=f"Invalid {field}")
    return parsed


def _normalize_imported_settings(raw_rows: Any, mode: str, current: dict[str, Any]) -> dict[str, Any]:
    if raw_rows is None:
        return {}
    if not isinstance(raw_rows, list):
        raise HTTPException(status_code=400, detail="Table guild_settings must be a list")
    cleaned: dict[str, Any] = {}
    for row in raw_rows:
        if not isinstance(row, dict):
            raise HTTPException(status_code=400, detail="Invalid row in guild_settings")
        for key in SETTINGS_COLUMNS:
            if key in row:
                cleaned[key] = normalize_setting_value(key, row[key])
    if cleaned:
        def _safe_int(value: Any, fallback: int) -> int:
            try:
                return int(value) if value is not None else fallback
            except (TypeError, ValueError):
                return fallback

        low_raw = cleaned.get("level_min_xp")
        high_raw = cleaned.get("level_max_xp")
        if low_raw is None:
            low = 15 if mode == "replace" else _safe_int(current.get("level_min_xp"), 15)
        else:
            low = int(low_raw)
        if high_raw is None:
            high = 25 if mode == "replace" else _safe_int(current.get("level_max_xp"), 25)
        else:
            high = int(high_raw)
        if low > high:
            raise HTTPException(status_code=400, detail="level_min_xp cannot be greater than level_max_xp")
    return cleaned


async def _import_snapshot(
    request: Request, guild_id: int, snapshot: dict[str, Any], mode: str
) -> dict[str, Any]:
    if not isinstance(snapshot, dict) or snapshot.get("format") != "prime-control-export":
        raise HTTPException(status_code=400, detail="Unsupported snapshot format")
    if str(snapshot.get("guild_id")) != str(guild_id):
        raise HTTPException(status_code=400, detail="Snapshot belongs to a different server")
    raw_tables = snapshot.get("tables")
    if not isinstance(raw_tables, dict):
        raise HTTPException(status_code=400, detail="Snapshot has no tables object")
    if mode not in {"merge", "replace"}:
        raise HTTPException(status_code=400, detail="mode must be merge or replace")

    unknown = [t for t in raw_tables if t not in ALLOWED_COLUMNS]
    if unknown:
        raise HTTPException(status_code=400, detail=f"Unknown snapshot table(s): {', '.join(unknown[:5])}")

    total_rows = 0
    for table, rows in raw_tables.items():
        if not isinstance(rows, list):
            raise HTTPException(status_code=400, detail=f"Table {table} must be a list")
        total_rows += len(rows)
        if total_rows > MAX_IMPORT_ROWS:
            raise HTTPException(status_code=400, detail="Snapshot is too large")
        if len(rows) > MAX_TABLE_ROWS:
            raise HTTPException(status_code=400, detail=f"Table {table} has too many rows")
        for row in rows:
            if not isinstance(row, dict):
                raise HTTPException(status_code=400, detail=f"Invalid row in {table}")

    db = request.app.state.db
    current_settings = await db.get_guild_settings(guild_id)
    cleaned_settings = _normalize_imported_settings(
        raw_tables.get("guild_settings"), mode, current_settings
    )
    written: dict[str, int] = {}

    try:
        async with db.transaction() as tx:
            if mode == "replace":
                for table in DELETE_ORDER:
                    if table in CHILD_TABLES:
                        parent, fk = CHILD_PARENT[table]
                        await tx.execute(
                            f"DELETE FROM {table} WHERE {fk} IN (SELECT id FROM {parent} WHERE guild_id=?)",
                            (guild_id,),
                        )
                    else:
                        await tx.execute(f"DELETE FROM {table} WHERE guild_id=?", (guild_id,))

            now = datetime.now(UTC).isoformat()
            if mode == "replace":
                await tx.execute(
                    "INSERT INTO guild_settings (guild_id, created_at, updated_at) VALUES (?, ?, ?)",
                    (guild_id, now, now),
                )
            else:
                await tx.execute(
                    "INSERT INTO guild_settings (guild_id, created_at, updated_at) VALUES (?, ?, ?) "
                    "ON CONFLICT(guild_id) DO NOTHING",
                    (guild_id, now, now),
                )
            for key, value in cleaned_settings.items():
                if key not in SETTINGS_COLUMNS:
                    continue
                await tx.execute(
                    f"UPDATE guild_settings SET {key} = ?, updated_at = ? WHERE guild_id = ?",
                    (value, now, guild_id),
                )
            settings_rows = raw_tables.get("guild_settings")
            if isinstance(settings_rows, list) and settings_rows:
                written["guild_settings"] = len(settings_rows)

            for table in IMPORT_ORDER:
                if table == "guild_settings":
                    continue
                rows = raw_tables.get(table)
                if not rows:
                    continue
                count = 0
                for row in rows:
                    data = {k: v for k, v in row.items() if k in ALLOWED_COLUMNS[table]}
                    if not data:
                        continue
                    if table in ID_KEYED_TABLES:
                        if "id" in data:
                            row_id = _positive_int(data["id"], f"{table}.id")
                            data["id"] = row_id
                            existing = await tx.fetchone(
                                f"SELECT guild_id FROM {table} WHERE id=?", (row_id,)
                            )
                            if existing is not None and str(existing["guild_id"]) != str(guild_id):
                                raise HTTPException(
                                    status_code=400,
                                    detail=f"Row id {row_id} in {table} belongs to another server",
                                )
                        data["guild_id"] = guild_id
                        cols = list(data.keys())
                        placeholders = ", ".join("?" for _ in cols)
                        col_sql = ", ".join(f'"{c}"' for c in cols)
                        verb = "INSERT OR IGNORE" if mode == "merge" else "INSERT"
                        await tx.execute(
                            f"{verb} INTO {table} ({col_sql}) VALUES ({placeholders})",
                            tuple(data[c] for c in cols),
                        )
                    elif table in GUILD_SCOPED_SIMPLE:
                        data["guild_id"] = guild_id
                        cols = list(data.keys())
                        placeholders = ", ".join("?" for _ in cols)
                        col_sql = ", ".join(f'"{c}"' for c in cols)
                        verb = "INSERT OR IGNORE" if mode == "merge" else "INSERT OR REPLACE"
                        await tx.execute(
                            f"{verb} INTO {table} ({col_sql}) VALUES ({placeholders})",
                            tuple(data[c] for c in cols),
                        )
                    elif table in CHILD_TABLES:
                        parent, fk = CHILD_PARENT[table]
                        if fk not in data:
                            raise HTTPException(status_code=400, detail=f"Row in {table} is missing {fk}")
                        parent_id = _positive_int(data[fk], f"{table}.{fk}")
                        data[fk] = parent_id
                        parent_row = await tx.fetchone(
                            f"SELECT guild_id FROM {parent} WHERE id=?", (parent_id,)
                        )
                        if parent_row is None or str(parent_row["guild_id"]) != str(guild_id):
                            raise HTTPException(
                                status_code=400,
                                detail=f"Row in {table} references a record outside this server",
                            )
                        if table == "suggestion_votes":
                            vote = data.get("vote")
                            if isinstance(vote, bool) or vote not in (-1, 1):
                                raise HTTPException(status_code=400, detail="Invalid suggestion vote value")
                        cols = list(data.keys())
                        placeholders = ", ".join("?" for _ in cols)
                        col_sql = ", ".join(f'"{c}"' for c in cols)
                        verb = "INSERT OR IGNORE" if mode == "merge" else "INSERT OR REPLACE"
                        await tx.execute(
                            f"{verb} INTO {table} ({col_sql}) VALUES ({placeholders})",
                            tuple(data[c] for c in cols),
                        )
                    else:
                        # e.g. levels: primary key is (guild_id, user_id), no row id.
                        data["guild_id"] = guild_id
                        cols = list(data.keys())
                        placeholders = ", ".join("?" for _ in cols)
                        col_sql = ", ".join(f'"{c}"' for c in cols)
                        verb = "INSERT OR IGNORE" if mode == "merge" else "INSERT OR REPLACE"
                        await tx.execute(
                            f"{verb} INTO {table} ({col_sql}) VALUES ({placeholders})",
                            tuple(data[c] for c in cols),
                        )
                    count += 1
                written[table] = count
    except HTTPException:
        raise
    except Exception as exc:
        log.warning("Snapshot import failed for guild %s: %s", guild_id, exc)
        raise HTTPException(
            status_code=400,
            detail="Snapshot could not be imported. Check that rows match the PRIME CONTROL export format.",
        ) from exc

    return {"ok": True, "mode": mode, "written": written, "total_rows": sum(written.values())}


@router.get("/{guild_id}/stats")
async def database_stats(
    guild_id: int,
    request: Request,
    guild=Depends(get_authorized_guild),
    _owner: Session = Depends(require_owner),
):
    db = request.app.state.db
    tables = [
        "guild_settings", "warnings", "mod_cases", "tickets", "ticket_members",
        "giveaways", "giveaway_entries", "levels", "level_rewards",
        "level_disabled_channels", "level_disabled_roles", "suggestions",
        "suggestion_votes", "autoroles", "reaction_roles", "automod_words",
        "automod_whitelist_roles", "automod_whitelist_channels", "auto_responses",
    ]
    total_counts: dict[str, int] = {}
    for table in tables:
        row = await db.fetchone(f"SELECT COUNT(*) AS c FROM {table}")
        total_counts[table] = int(row["c"]) if row else 0
    backups = _list_backups()
    file_size = None
    if not db.use_remote:
        try:
            file_size = os.path.getsize(db.path)
        except OSError:
            file_size = None
    return {
        "backend": db.backend,
        "remote": bool(db.use_remote),
        "database_file": None if db.use_remote else os.path.basename(db.path),
        "size_bytes": file_size,
        "backup_count": len(backups),
        "table_counts": total_counts,
    }


def _list_backups() -> list[dict[str, Any]]:
    backup_dir = Path(web_settings.backup_dir)
    if not backup_dir.exists():
        return []
    paths = []
    for path in backup_dir.glob(BACKUP_GLOB):
        if not BACKUP_NAME_RE.match(path.name) or not path.is_file():
            continue
        paths.append(path)
    try:
        paths.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    except OSError:
        pass
    out = []
    for path in paths:
        try:
            stat = path.stat()
        except OSError:
            continue
        out.append({
            "filename": path.name,
            "size_bytes": stat.st_size,
            "created_at": datetime.fromtimestamp(stat.st_mtime, UTC).isoformat(),
        })
    return out


@router.get("/{guild_id}/backups")
async def list_backups(
    guild_id: int,
    request: Request,
    guild=Depends(get_authorized_guild),
    _owner: Session = Depends(require_owner),
):
    return {"backups": _list_backups()}


@router.post("/{guild_id}/backup")
async def create_backup(
    guild_id: int,
    request: Request,
    guild=Depends(get_authorized_guild),
    _owner: Session = Depends(require_owner),
    _=Depends(require_csrf),
):
    try:
        dest = await request.app.state.db.backup(web_settings.backup_dir)
    except Exception as exc:
        log.exception("Database backup failed")
        raise HTTPException(status_code=500, detail="Backup failed. Check the backend logs for details.") from exc
    path = Path(dest)
    stat = path.stat()
    return {
        "ok": True,
        "backup": {
            "filename": path.name,
            "size_bytes": stat.st_size,
            "created_at": datetime.fromtimestamp(stat.st_mtime, UTC).isoformat(),
        },
        "backups": _list_backups(),
    }


@router.get("/{guild_id}/backups/{filename}/download")
async def download_backup(
    guild_id: int,
    filename: str,
    request: Request,
    guild=Depends(get_authorized_guild),
    _owner: Session = Depends(require_owner),
):
    if not BACKUP_NAME_RE.match(filename) or "/" in filename or "\\" in filename or ".." in filename:
        raise HTTPException(status_code=400, detail="Invalid backup filename")
    backup_dir = Path(web_settings.backup_dir).resolve()
    target = (backup_dir / filename).resolve()
    if target.parent != backup_dir or not target.is_file():
        raise HTTPException(status_code=404, detail="Backup not found")
    return FileResponse(target, media_type="application/octet-stream", filename=filename)


@router.get("/{guild_id}/export")
async def export_guild(guild_id: int, request: Request, guild=Depends(get_authorized_guild)):
    return await _export_snapshot(request, guild_id)


@router.post("/{guild_id}/import")
async def import_guild(
    guild_id: int,
    payload: dict[str, Any],
    request: Request,
    guild=Depends(get_authorized_guild),
    _=Depends(require_csrf),
):
    mode = str(payload.get("mode") or "merge").strip().lower()
    snapshot = payload.get("snapshot")
    if snapshot is None:
        # Allow posting the snapshot document directly at the top level.
        snapshot = {k: v for k, v in payload.items() if k != "mode"}
    if not isinstance(snapshot, dict):
        raise HTTPException(status_code=400, detail="snapshot must be a JSON object")
    return await _import_snapshot(request, guild_id, snapshot, mode)
