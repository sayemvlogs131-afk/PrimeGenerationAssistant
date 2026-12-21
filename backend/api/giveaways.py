from __future__ import annotations

import random
from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, Body, Depends, HTTPException, Request

from backend.security.deps import require_csrf
from backend.security.guild import get_authorized_guild
from backend.utils.rest_helpers import TEXT_CHANNEL_TYPES, get_channel_from_guild, parse_id
from utils.helpers import parse_duration

router = APIRouter(prefix="/giveaways", tags=["giveaways"])

GIVEAWAY_BUTTON = {
    "type": 1,
    "components": [
        {
            "type": 2,
            "style": 3,
            "label": "Enter Giveaway",
            "emoji": {"name": "🎉"},
            "custom_id": "pg:giveaway:enter",
        }
    ],
}


def _s(value: Any) -> str | None:
    return str(value) if value is not None else None


def _dt(value: Any) -> datetime | None:
    try:
        dt = datetime.fromisoformat(str(value))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=UTC)
        return dt
    except Exception:
        return None


def _active_embed(row: Any) -> dict[str, Any]:
    ends = _dt(row["ends_at"])
    ts = int(ends.timestamp()) if ends else 0
    return {
        "title": "🎉 Giveaway",
        "description": (
            f"**Prize:** {row['prize']}\n"
            f"**Winners:** {row['winners_count']}\n"
            f"**Ends:** <t:{ts}:R> (<t:{ts}:F>)\n"
            f"**Hosted by:** <@{row['host_id']}>\n\n"
            "Click the button below to enter!"
        ),
        "color": 0x2B2D7F,
        "footer": {"text": "ᴘʀɪᴍᴇ ɢᴇɴᴇʀᴀᴛɪᴏɴ ᴀssɪsᴛᴀɴᴛ • Giveaway"},
    }


def _ended_embed(row: Any, winner_ids: list[int]) -> dict[str, Any]:
    return {
        "title": "🎉 Giveaway Ended",
        "description": f"**Prize:** {row['prize']}\n**Hosted by:** <@{row['host_id']}>",
        "color": 0x2ECC71,
        "fields": [
            {
                "name": "Winner(s)",
                "value": ", ".join(f"<@{w}>" for w in winner_ids) if winner_ids else "No valid entries.",
                "inline": False,
            }
        ],
        "footer": {"text": "ᴘʀɪᴍᴇ ɢᴇɴᴇʀᴀᴛɪᴏɴ ᴀssɪsᴛᴀɴᴛ • Giveaway"},
    }


def _giveaway_dict(row: Any) -> dict[str, Any]:
    data = dict(row)
    now = datetime.now(UTC)
    ends = _dt(data.get("ends_at"))
    data["id"] = int(data["id"])
    for key in ("guild_id", "channel_id", "message_id", "host_id"):
        data[key] = _s(data.get(key))
    data["winners_count"] = int(data.get("winners_count") or 1)
    data["ended"] = int(data.get("ended") or 0)
    if "entries_count" in data:
        data["entries_count"] = int(data.get("entries_count") or 0)
    data["effective_status"] = (
        "ended" if data["ended"] == 1 or (ends is not None and ends <= now) else "active"
    )
    return data


async def _get_giveaway(request: Request, guild_id: int, giveaway_id: int) -> Any:
    row = await request.app.state.db.fetchone(
        "SELECT * FROM giveaways WHERE guild_id=? AND id=?", (guild_id, giveaway_id)
    )
    if not row:
        raise HTTPException(status_code=404, detail="Giveaway not found")
    return row


async def _entry_ids(request: Request, giveaway_id: int) -> list[int]:
    rows = await request.app.state.db.fetchall(
        "SELECT user_id FROM giveaway_entries WHERE giveaway_id=? ORDER BY user_id ASC", (giveaway_id,)
    )
    return [int(r["user_id"]) for r in rows]


def _pick(users: list[int], count: int) -> list[int]:
    if not users:
        return []
    count = max(1, min(count, len(users)))
    return random.sample(users, count)


@router.get("/{guild_id}")
async def list_giveaways(guild_id: int, request: Request, guild=Depends(get_authorized_guild)):
    rows = await request.app.state.db.fetchall(
        "SELECT g.*, (SELECT COUNT(*) FROM giveaway_entries e WHERE e.giveaway_id = g.id) AS entries_count "
        "FROM giveaways g WHERE g.guild_id=? ORDER BY g.id DESC LIMIT 100",
        (guild_id,),
    )
    out = [_giveaway_dict(row) for row in rows]
    active = sum(1 for g in out if g["effective_status"] == "active")
    return {"giveaways": out, "active": active, "total": len(out)}


@router.post("/{guild_id}")
async def create_giveaway(
    guild_id: int,
    payload: dict[str, Any],
    request: Request,
    guild=Depends(get_authorized_guild),
    session=Depends(require_csrf),
):
    prize = str(payload.get("prize") or "").strip()[:256]
    if not prize:
        raise HTTPException(status_code=400, detail="prize is required")
    channel_id = parse_id(payload.get("channel_id"), "channel_id")
    channel = await get_channel_from_guild(request, guild_id, channel_id)
    if channel.get("type") not in TEXT_CHANNEL_TYPES:
        raise HTTPException(status_code=400, detail="Giveaway channel must be a text channel")
    try:
        winners = int(payload.get("winners_count") or 1)
    except Exception:
        raise HTTPException(status_code=400, detail="winners_count must be a number")
    if not 1 <= winners <= 20:
        raise HTTPException(status_code=400, detail="winners_count must be between 1 and 20")
    duration_raw = str(payload.get("duration") or "").strip()
    td = parse_duration(duration_raw)
    if not td:
        raise HTTPException(status_code=400, detail="Invalid duration. Use formats like 10m, 1h, 2d.")
    seconds = td.total_seconds()
    if seconds < 10 or seconds > 60 * 60 * 24 * 30:
        raise HTTPException(status_code=400, detail="Duration must be between 10 seconds and 30 days")
    ends_at = datetime.now(UTC) + td
    row_stub = {
        "prize": prize,
        "winners_count": winners,
        "ends_at": ends_at.isoformat(),
        "host_id": session.user_id,
    }
    msg = await request.app.state.discord.send_message(
        channel_id, {"embeds": [_active_embed(row_stub)], "components": [GIVEAWAY_BUTTON]}
    )
    created_at = datetime.now(UTC).isoformat()
    try:
        cur = await request.app.state.db.execute(
            "INSERT INTO giveaways (guild_id, channel_id, message_id, host_id, prize, winners_count, ends_at, ended, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, 0, ?)",
            (guild_id, channel_id, int(msg["id"]), session.user_id, prize, winners, ends_at.isoformat(), created_at),
        )
    except Exception:
        # Remove the posted message if we could not record the giveaway.
        try:
            await request.app.state.discord.delete_message(channel_id, int(msg["id"]), reason="PRIME CONTROL: giveaway save failed")
        except Exception:
            pass
        raise
    return {
        "ok": True,
        "id": int(cur.lastrowid),
        "message_id": str(msg["id"]),
        "channel_id": str(channel_id),
        "channel_name": channel.get("name"),
        "ends_at": ends_at.isoformat(),
    }


@router.post("/{guild_id}/{giveaway_id}/end")
async def end_giveaway(
    guild_id: int,
    giveaway_id: int,
    request: Request,
    guild=Depends(get_authorized_guild),
    _=Depends(require_csrf),
):
    row = await _get_giveaway(request, guild_id, giveaway_id)
    if int(row["ended"] or 0) == 1:
        raise HTTPException(status_code=400, detail="Giveaway has already ended")
    entries = await _entry_ids(request, giveaway_id)
    winners = _pick(entries, int(row["winners_count"]))
    await request.app.state.db.execute("UPDATE giveaways SET ended=1 WHERE id=?", (giveaway_id,))
    api = request.app.state.discord
    message_updated = False
    announcement_sent = False
    try:
        await api.edit_message(int(row["channel_id"]), int(row["message_id"]), {
            "embeds": [_ended_embed(row, winners)],
            "components": [],
        })
        message_updated = True
    except HTTPException:
        pass
    try:
        if winners:
            await api.send_message(int(row["channel_id"]), {
                "content": f"Congratulations {', '.join(f'<@{w}>' for w in winners)}! You won **{row['prize']}**!"
            })
        else:
            await api.send_message(int(row["channel_id"]), {
                "embeds": [{
                    "title": "No Winners",
                    "description": f"No one entered the giveaway for **{row['prize']}**.",
                    "color": 0xF5B041,
                }]
            })
        announcement_sent = True
    except HTTPException:
        pass
    return {
        "ok": True,
        "status": "ended",
        "winners": [str(w) for w in winners],
        "entries_count": len(entries),
        "message_updated": message_updated,
        "announcement_sent": announcement_sent,
    }


@router.post("/{guild_id}/{giveaway_id}/reroll")
async def reroll_giveaway(
    guild_id: int,
    giveaway_id: int,
    request: Request,
    payload: dict[str, Any] | None = Body(default=None),
    guild=Depends(get_authorized_guild),
    _=Depends(require_csrf),
):
    payload = payload or {}
    row = await _get_giveaway(request, guild_id, giveaway_id)
    entries = await _entry_ids(request, giveaway_id)
    if not entries:
        raise HTTPException(status_code=400, detail="There are no entries to reroll")
    try:
        count = int(payload.get("count") or 1)
    except Exception:
        count = 1
    count = max(1, min(count, int(row["winners_count"]), len(entries)))
    winners = _pick(entries, count)
    api = request.app.state.discord
    announcement_sent = False
    try:
        await api.send_message(int(row["channel_id"]), {
            "content": (
                f"🎉 Reroll winner{'s' if len(winners) > 1 else ''}: "
                f"{', '.join(f'<@{w}>' for w in winners)} for **{row['prize']}**!"
            )
        })
        announcement_sent = True
    except HTTPException:
        pass
    return {
        "ok": True,
        "winners": [str(w) for w in winners],
        "announcement_sent": announcement_sent,
    }


@router.delete("/{guild_id}/{giveaway_id}")
async def cancel_giveaway(
    guild_id: int,
    giveaway_id: int,
    request: Request,
    guild=Depends(get_authorized_guild),
    _=Depends(require_csrf),
):
    row = await _get_giveaway(request, guild_id, giveaway_id)
    db = request.app.state.db
    await db.execute("DELETE FROM giveaway_entries WHERE giveaway_id=?", (giveaway_id,))
    await db.execute("DELETE FROM giveaways WHERE id=?", (giveaway_id,))
    message_updated = False
    try:
        await request.app.state.discord.edit_message(int(row["channel_id"]), int(row["message_id"]), {
            "embeds": [{
                "title": "🎉 Giveaway Cancelled",
                "description": f"Prize: **{row['prize']}**\nThis giveaway was cancelled.",
                "color": 0xFF5D6C,
            }],
            "components": [],
        })
        message_updated = True
    except HTTPException:
        pass
    return {"ok": True, "message_updated": message_updated}


@router.get("/{guild_id}/{giveaway_id}/entries")
async def giveaway_entries(
    guild_id: int,
    giveaway_id: int,
    request: Request,
    guild=Depends(get_authorized_guild),
):
    row = await _get_giveaway(request, guild_id, giveaway_id)
    rows = await request.app.state.db.fetchall(
        "SELECT user_id FROM giveaway_entries WHERE giveaway_id=? ORDER BY user_id ASC", (giveaway_id,)
    )
    ids = [str(r["user_id"]) for r in rows]
    return {
        "entries": ids,
        "count": len(ids),
        "giveaway": _giveaway_dict(row),
    }
