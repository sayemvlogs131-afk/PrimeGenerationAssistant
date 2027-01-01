from __future__ import annotations

import json
import logging
import random
from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, Body, Depends, HTTPException, Request

from backend.security.deps import require_csrf
from backend.security.guild import get_authorized_guild
from backend.utils.rest_helpers import TEXT_CHANNEL_TYPES, get_channel_from_guild, parse_id
from utils.helpers import parse_duration

router = APIRouter(prefix="/giveaways", tags=["giveaways"])
log = logging.getLogger("prime-control")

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
            "Click the button below or react 🎉 to enter!\n"
            "Entries made while the bot is offline are counted automatically when it reconnects."
        ),
        "color": 0x2B2D7F,
        "footer": {"text": "ᴘʀɪᴍᴇ ɢᴇɴᴇʀᴀᴛɪᴏɴ ᴀssɪsᴛᴀɴᴛ • Giveaway"},
    }


def _ended_embed(row: Any, winner_ids: list[int], entries_count: int | None = None) -> dict[str, Any]:
    description = f"**Prize:** {row['prize']}\n"
    if entries_count is not None:
        description += f"**Entries:** {entries_count}\n"
    description += f"**Hosted by:** <@{row['host_id']}>"
    return {
        "title": "🎉 Giveaway Ended",
        "description": description,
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


def _pick(users: list[int], count: int, exclude: set[int] | None = None) -> list[int]:
    pool = list(users)
    if exclude:
        remaining = [u for u in pool if u not in exclude]
        if remaining:
            pool = remaining
    if not pool:
        return []
    count = max(1, min(count, len(pool)))
    return random.sample(pool, count)


def _winner_ids(row: Any) -> list[int]:
    try:
        raw = row["winner_ids"]
    except (KeyError, IndexError, TypeError):
        return []
    if not raw:
        return []
    try:
        data = json.loads(raw)
    except (TypeError, ValueError):
        return []
    if not isinstance(data, list):
        return []
    out: list[int] = []
    for value in data:
        try:
            out.append(int(value))
        except (TypeError, ValueError):
            continue
    return out


async def _eligible_reaction_user(api: Any, guild_id: int, user_id: int, giveaway_id: int) -> bool:
    """Reaction users only count if they are still a (non-bot) member of the guild."""
    try:
        member = await api.get_member(guild_id, user_id)
    except HTTPException as exc:
        if getattr(exc, "status_code", 0) == 404:
            return False
        log.warning(
            "Could not verify giveaway %s entrant %s (HTTP %s).",
            giveaway_id,
            user_id,
            getattr(exc, "status_code", 0),
        )
        raise HTTPException(
            status_code=502,
            detail="Could not verify giveaway entries with Discord. Please try again.",
        ) from exc
    except Exception as exc:
        log.warning("Network error verifying giveaway %s entrant %s: %s", giveaway_id, user_id, exc)
        raise HTTPException(
            status_code=502,
            detail="Could not verify giveaway entries with Discord. Please try again.",
        ) from exc
    if isinstance(member, dict):
        user = member.get("user") if isinstance(member.get("user"), dict) else member
        if user.get("bot"):
            return False
    return True


async def _reconcile_reaction_entries(request: Request, row: Any) -> int:
    """Import 🎉 reaction users into giveaway_entries (for entries while the bot was offline)."""
    api = request.app.state.discord
    db = request.app.state.db
    giveaway_id = int(row["id"])
    guild_id = int(row["guild_id"])
    existing_rows = await db.fetchall(
        "SELECT user_id FROM giveaway_entries WHERE giveaway_id=?", (giveaway_id,)
    )
    existing = {int(r["user_id"]) for r in existing_rows}
    reaction_rows = await db.fetchall(
        "SELECT user_id FROM giveaway_entries WHERE giveaway_id=? AND source='reaction'",
        (giveaway_id,),
    )
    reaction_entries = {int(r["user_id"]) for r in reaction_rows}
    added = 0
    after: str | None = None
    complete_read = True
    reactor_ids: set[int] = set()
    for page in range(100):
        if page == 99:
            # We cannot know whether page 100 would be non-empty; do not prune.
            complete_read = False
        try:
            users = await api.get_reaction_users(
                int(row["channel_id"]),
                int(row["message_id"]),
                "🎉",
                after=after,
                limit=100,
            )
        except HTTPException as exc:
            status = getattr(exc, "status_code", 0)
            if status in (403, 404):
                complete_read = False
                log.warning(
                    "Could not read reactions for giveaway %s (HTTP %s); using stored entries.",
                    giveaway_id,
                    status,
                )
                break
            raise HTTPException(
                status_code=502,
                detail="Could not read giveaway reactions from Discord. Please try again.",
            ) from exc
        except Exception as exc:
            log.warning("Network error reading giveaway reactions for %s: %s", giveaway_id, exc)
            raise HTTPException(
                status_code=502,
                detail="Could not read giveaway reactions from Discord. Please try again.",
            ) from exc
        if not isinstance(users, list) or not users:
            break
        for user in users:
            if not isinstance(user, dict) or user.get("bot"):
                continue
            try:
                uid = int(user.get("id"))
            except (TypeError, ValueError):
                continue
            reactor_ids.add(uid)
            if uid in existing:
                continue
            if not await _eligible_reaction_user(api, guild_id, uid, giveaway_id):
                continue
            existing.add(uid)
            await db.execute(
                "INSERT OR IGNORE INTO giveaway_entries (giveaway_id, user_id, source, entered_at) "
                "VALUES (?, ?, 'reaction', ?)",
                (giveaway_id, uid, datetime.now(UTC).isoformat()),
            )
            added += 1
        if len(users) < 100:
            break
        last = users[-1]
        last_id = last.get("id") if isinstance(last, dict) else None
        if not last_id or str(last_id) == str(after):
            complete_read = False
            break
        after = str(last_id)

    if complete_read:
        # Reaction entries are backed by the reaction: if someone removed their
        # reaction while the bot was offline, drop the stale reaction-sourced
        # entry. Button entries are durable and never pruned here.
        for uid in sorted(reaction_entries - reactor_ids):
            cur = await db.execute(
                "DELETE FROM giveaway_entries WHERE giveaway_id=? AND user_id=? AND source='reaction'",
                (giveaway_id, uid),
            )
            if getattr(cur, "rowcount", 1) > 0:
                existing.discard(uid)
    return added


@router.get("/{guild_id}")
async def list_giveaways(guild_id: int, request: Request, guild=Depends(get_authorized_guild)):
    rows = await request.app.state.db.fetchall(
        "SELECT g.*, (SELECT COUNT(*) FROM giveaway_entries e WHERE e.giveaway_id = g.id) AS entries_count "
        "FROM giveaways g WHERE g.guild_id=? ORDER BY g.id DESC LIMIT 100",
        (guild_id,),
    )
    out = [_giveaway_dict(row) for row in rows]
    all_rows = await request.app.state.db.fetchall(
        "SELECT ended, ends_at FROM giveaways WHERE guild_id=?", (guild_id,)
    )
    now = datetime.now(UTC)
    active = sum(
        1
        for r in all_rows
        if int(r["ended"] or 0) == 0
        and (_dt(r["ends_at"]) is None or _dt(r["ends_at"]) > now)
    )
    return {"giveaways": out, "active": active, "total": len(all_rows)}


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
    raw_winners = payload.get("winners_count")
    if raw_winners in (None, ""):
        winners = 1
    else:
        if isinstance(raw_winners, bool):
            raise HTTPException(status_code=400, detail="winners_count must be a number")
        try:
            winners = int(raw_winners)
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
    reaction_added = False
    try:
        await request.app.state.discord.add_reaction(channel_id, int(msg["id"]), "🎉")
        reaction_added = True
    except Exception as exc:
        log.warning("Could not add giveaway entry reaction to message %s: %s", msg.get("id"), exc)
    return {
        "ok": True,
        "id": int(cur.lastrowid),
        "message_id": str(msg["id"]),
        "channel_id": str(channel_id),
        "channel_name": channel.get("name"),
        "ends_at": ends_at.isoformat(),
        "reaction_added": reaction_added,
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
    recovered = await _reconcile_reaction_entries(request, row)
    entries = await _entry_ids(request, giveaway_id)
    winners = _pick(entries, int(row["winners_count"]))
    ended_at = datetime.now(UTC).isoformat()
    cur = await request.app.state.db.execute(
        "UPDATE giveaways SET ended=1, ended_at=?, winner_ids=? WHERE guild_id=? AND id=? AND ended=0",
        (ended_at, json.dumps(winners), guild_id, giveaway_id),
    )
    if getattr(cur, "rowcount", 1) == 0:
        raise HTTPException(status_code=409, detail="Giveaway was already ended by another process.")
    api = request.app.state.discord
    message_updated = False
    announcement_sent = False
    try:
        await api.edit_message(int(row["channel_id"]), int(row["message_id"]), {
            "embeds": [_ended_embed(row, winners, len(entries))],
            "components": [],
        })
        message_updated = True
    except Exception as exc:
        log.warning("Could not update ended giveaway %s message: %s", giveaway_id, exc)
    try:
        if winners:
            await api.send_message(int(row["channel_id"]), {
                "content": f"Congratulations {', '.join(f'<@{w}>' for w in winners)}! You won **{row['prize']}**! ({len(entries)} entries)"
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
    except Exception as exc:
        log.warning("Could not announce ended giveaway %s: %s", giveaway_id, exc)
    return {
        "ok": True,
        "status": "ended",
        "winners": [str(w) for w in winners],
        "entries_count": len(entries),
        "recovered_entries": recovered,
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
    if int(row["ended"] or 0) != 1:
        raise HTTPException(status_code=400, detail="End the giveaway before rerolling winners")
    entries = await _entry_ids(request, giveaway_id)
    if not entries:
        raise HTTPException(status_code=400, detail="There are no entries to reroll")
    try:
        count = int(payload.get("count") or 1)
    except Exception:
        count = 1
    previous = set(_winner_ids(row))
    previous_raw = str(row["winner_ids"]) if row["winner_ids"] is not None else ""
    eligible = [uid for uid in entries if uid not in previous]
    if previous and not eligible:
        raise HTTPException(status_code=400, detail="No other entries are available to reroll")
    pool = eligible if previous else entries
    count = max(1, min(count, int(row["winners_count"]), len(pool)))
    winners = _pick(pool, count)
    # Compare-and-swap on winner_ids prevents two concurrent rerolls from
    # both announcing winners based on the same previous result.
    cur = await request.app.state.db.execute(
        "UPDATE giveaways SET winner_ids=? WHERE guild_id=? AND id=? AND ended=1 "
        "AND COALESCE(winner_ids, '')=?",
        (json.dumps(winners), guild_id, giveaway_id, previous_raw),
    )
    if getattr(cur, "rowcount", 1) == 0:
        raise HTTPException(status_code=409, detail="Giveaway state changed while rerolling. Please refresh.")
    api = request.app.state.discord
    message_updated = False
    try:
        await api.edit_message(int(row["channel_id"]), int(row["message_id"]), {
            "embeds": [_ended_embed(row, winners, len(entries))],
            "components": [],
        })
        message_updated = True
    except Exception as exc:
        log.warning("Could not update rerolled giveaway %s message: %s", giveaway_id, exc)
    announcement_sent = False
    try:
        await api.send_message(int(row["channel_id"]), {
            "content": (
                f"🎉 Reroll winner{'s' if len(winners) > 1 else ''}: "
                f"{', '.join(f'<@{w}>' for w in winners)} for **{row['prize']}**!"
            )
        })
        announcement_sent = True
    except Exception as exc:
        log.warning("Could not announce rerolled giveaway %s: %s", giveaway_id, exc)
    return {
        "ok": True,
        "winners": [str(w) for w in winners],
        "message_updated": message_updated,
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
    async with db.transaction() as tx:
        await tx.execute(
            "DELETE FROM giveaway_entries WHERE giveaway_id IN "
            "(SELECT id FROM giveaways WHERE guild_id=? AND id=?)",
            (guild_id, giveaway_id),
        )
        cur = await tx.execute(
            "DELETE FROM giveaways WHERE guild_id=? AND id=?", (guild_id, giveaway_id)
        )
        if getattr(cur, "rowcount", 1) == 0:
            raise HTTPException(status_code=404, detail="Giveaway not found")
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
    except Exception as exc:
        log.warning("Could not mark cancelled giveaway %s message: %s", giveaway_id, exc)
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
