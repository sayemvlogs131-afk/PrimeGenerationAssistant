from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request

from backend.api.settings import serialize_settings
from backend.security.deps import require_csrf
from backend.security.guild import get_authorized_guild
from backend.services.webhook_sender import build_avatar_url
from backend.utils.rest_helpers import (
    TEXT_CHANNEL_TYPES,
    VOICE_CHANNEL_TYPES,
    assert_role_manageable,
    get_channel_from_guild,
    get_role_or_404,
    parse_id,
)

router = APIRouter(prefix="/data", tags=["data"])


def _ticket_row(row: Any) -> dict[str, Any]:
    data = dict(row)
    data["id"] = int(data["id"])
    data["guild_id"] = str(data["guild_id"])
    data["ticket_number"] = int(data.get("ticket_number") or 0)
    for key in ("channel_id", "owner_id", "claimed_by"):
        data[key] = str(data[key]) if data.get(key) is not None else None
    return data


def _giveaway_row(row: Any) -> dict[str, Any]:
    data = dict(row)
    data["id"] = int(data["id"])
    for key in ("guild_id", "channel_id", "message_id", "host_id"):
        data[key] = str(data[key]) if data.get(key) is not None else None
    data["ended"] = int(data.get("ended") or 0)
    return data


def _suggestion_row(row: Any) -> dict[str, Any]:
    data = dict(row)
    data["id"] = int(data["id"])
    for key in ("guild_id", "channel_id", "message_id", "author_id", "reviewed_by"):
        data[key] = str(data[key]) if data.get(key) is not None else None
    return data


@router.get("/{guild_id}/tickets")
async def tickets(guild_id: int, request: Request, guild=Depends(get_authorized_guild)):
    rows = await request.app.state.db.fetchall(
        "SELECT * FROM tickets WHERE guild_id=? ORDER BY id DESC LIMIT 100", (guild_id,)
    )
    return {"tickets": [_ticket_row(r) for r in rows]}


@router.get("/{guild_id}/giveaways")
async def giveaways(guild_id: int, request: Request, guild=Depends(get_authorized_guild)):
    rows = await request.app.state.db.fetchall(
        "SELECT * FROM giveaways WHERE guild_id=? ORDER BY id DESC LIMIT 100", (guild_id,)
    )
    return {"giveaways": [_giveaway_row(r) for r in rows]}


@router.get("/{guild_id}/suggestions")
async def suggestions(guild_id: int, request: Request, guild=Depends(get_authorized_guild)):
    rows = await request.app.state.db.fetchall(
        "SELECT * FROM suggestions WHERE guild_id=? ORDER BY id DESC LIMIT 100", (guild_id,)
    )
    return {"suggestions": [_suggestion_row(r) for r in rows]}


@router.get("/{guild_id}/leveling")
async def leveling(guild_id: int, request: Request, guild=Depends(get_authorized_guild)):
    db = request.app.state.db
    top = await db.fetchall(
        "SELECT user_id, xp, level, last_xp_at FROM levels WHERE guild_id=? ORDER BY xp DESC, level DESC LIMIT 100",
        (guild_id,),
    )
    rewards = await db.fetchall(
        "SELECT level, role_id FROM level_rewards WHERE guild_id=? ORDER BY level ASC", (guild_id,)
    )
    disabled_channels = await db.fetchall(
        "SELECT channel_id FROM level_disabled_channels WHERE guild_id=?", (guild_id,)
    )
    disabled_roles = await db.fetchall(
        "SELECT role_id FROM level_disabled_roles WHERE guild_id=?", (guild_id,)
    )
    # Best-effort member enrichment for nice leaderboard labels.
    member_map: dict[str, dict[str, Any]] = {}
    try:
        members = await request.app.state.discord.get_all_members(guild_id)
        for m in members or []:
            u = m.get("user") or {}
            if not u.get("id"):
                continue
            avatar = u.get("avatar")
            try:
                avatar_url = build_avatar_url(int(u["id"]), str(avatar)) if avatar else None
            except (TypeError, ValueError):
                avatar_url = None
            member_map[str(u["id"])] = {
                "display_name": m.get("nick") or u.get("global_name") or u.get("username"),
                "username": u.get("username"),
                "avatar": avatar_url,
                "bot": bool(u.get("bot")),
            }
    except Exception:
        member_map = {}
    leaderboard = []
    for r in top:
        uid = str(r["user_id"])
        info = member_map.get(uid) or {}
        leaderboard.append({
            "user_id": uid,
            "xp": int(r["xp"] or 0),
            "level": int(r["level"] or 0),
            "last_xp_at": r["last_xp_at"],
            "display_name": info.get("display_name"),
            "username": info.get("username"),
            "avatar": info.get("avatar"),
        })
    return {
        "leaderboard": leaderboard,
        "rewards": [
            {"level": int(r["level"]), "role_id": str(r["role_id"])} for r in rewards
        ],
        "disabled_channels": [str(r["channel_id"]) for r in disabled_channels],
        "disabled_roles": [str(r["role_id"]) for r in disabled_roles],
    }


@router.post("/{guild_id}/leveling/rewards")
async def add_level_reward(
    guild_id: int,
    payload: dict[str, Any],
    request: Request,
    guild=Depends(get_authorized_guild),
    _=Depends(require_csrf),
):
    role_id = parse_id(payload.get("role_id"), "role_id")
    try:
        level = int(payload.get("level"))
    except Exception:
        raise HTTPException(status_code=400, detail="level must be a number")
    if not 1 <= level <= 500:
        raise HTTPException(status_code=400, detail="level must be between 1 and 500")
    await assert_role_manageable(request, guild_id, role_id)
    await request.app.state.db.execute(
        "INSERT OR REPLACE INTO level_rewards (guild_id, level, role_id) VALUES (?, ?, ?)",
        (guild_id, level, role_id),
    )
    return {"ok": True, "level": level, "role_id": str(role_id)}


@router.delete("/{guild_id}/leveling/rewards/{level}/{role_id}")
async def remove_level_reward(
    guild_id: int,
    level: int,
    role_id: int,
    request: Request,
    guild=Depends(get_authorized_guild),
    _=Depends(require_csrf),
):
    await request.app.state.db.execute(
        "DELETE FROM level_rewards WHERE guild_id=? AND level=? AND role_id=?",
        (guild_id, level, role_id),
    )
    return {"ok": True}


@router.post("/{guild_id}/leveling/disabled-channels")
async def disable_level_channel(
    guild_id: int,
    payload: dict[str, Any],
    request: Request,
    guild=Depends(get_authorized_guild),
    _=Depends(require_csrf),
):
    channel_id = parse_id(payload.get("channel_id"), "channel_id")
    channel = await get_channel_from_guild(request, guild_id, channel_id)
    if channel.get("type") not in (TEXT_CHANNEL_TYPES | VOICE_CHANNEL_TYPES):
        raise HTTPException(status_code=400, detail="Choose a text or voice channel")
    await request.app.state.db.execute(
        "INSERT OR IGNORE INTO level_disabled_channels (guild_id, channel_id) VALUES (?, ?)",
        (guild_id, channel_id),
    )
    return {"ok": True, "channel_id": str(channel_id)}


@router.delete("/{guild_id}/leveling/disabled-channels/{channel_id}")
async def enable_level_channel(
    guild_id: int,
    channel_id: int,
    request: Request,
    guild=Depends(get_authorized_guild),
    _=Depends(require_csrf),
):
    await request.app.state.db.execute(
        "DELETE FROM level_disabled_channels WHERE guild_id=? AND channel_id=?",
        (guild_id, channel_id),
    )
    return {"ok": True}


@router.post("/{guild_id}/leveling/disabled-roles")
async def disable_level_role(
    guild_id: int,
    payload: dict[str, Any],
    request: Request,
    guild=Depends(get_authorized_guild),
    _=Depends(require_csrf),
):
    role_id = parse_id(payload.get("role_id"), "role_id")
    await get_role_or_404(request, guild_id, role_id)
    await request.app.state.db.execute(
        "INSERT OR IGNORE INTO level_disabled_roles (guild_id, role_id) VALUES (?, ?)",
        (guild_id, role_id),
    )
    return {"ok": True, "role_id": str(role_id)}


@router.delete("/{guild_id}/leveling/disabled-roles/{role_id}")
async def enable_level_role(
    guild_id: int,
    role_id: int,
    request: Request,
    guild=Depends(get_authorized_guild),
    _=Depends(require_csrf),
):
    await request.app.state.db.execute(
        "DELETE FROM level_disabled_roles WHERE guild_id=? AND role_id=?",
        (guild_id, role_id),
    )
    return {"ok": True}


@router.get("/{guild_id}/automod")
async def automod(guild_id: int, request: Request, guild=Depends(get_authorized_guild)):
    db = request.app.state.db
    settings = serialize_settings(await db.get_guild_settings(guild_id))
    words = await db.fetchall("SELECT word FROM automod_words WHERE guild_id=? ORDER BY word ASC", (guild_id,))
    wl_roles = await db.fetchall("SELECT role_id FROM automod_whitelist_roles WHERE guild_id=?", (guild_id,))
    wl_channels = await db.fetchall("SELECT channel_id FROM automod_whitelist_channels WHERE guild_id=?", (guild_id,))
    return {
        "settings": settings,
        "banned_words": [r["word"] for r in words],
        "whitelist_roles": [str(r["role_id"]) for r in wl_roles],
        "whitelist_channels": [str(r["channel_id"]) for r in wl_channels],
    }


@router.post("/{guild_id}/automod/words")
async def automod_add_word(
    guild_id: int,
    payload: dict[str, Any],
    request: Request,
    guild=Depends(get_authorized_guild),
    _=Depends(require_csrf),
):
    word = str(payload.get("word") or "").strip().lower()
    if not word:
        raise HTTPException(status_code=400, detail="word is required")
    if len(word) > 64:
        raise HTTPException(status_code=400, detail="word must be 64 characters or fewer")
    if any(ch.isspace() for ch in word):
        raise HTTPException(status_code=400, detail="word cannot contain spaces")
    await request.app.state.db.execute(
        "INSERT OR IGNORE INTO automod_words(guild_id, word) VALUES(?,?)", (guild_id, word)
    )
    return {"ok": True, "word": word}


@router.delete("/{guild_id}/automod/words/{word}")
async def automod_remove_word(
    guild_id: int,
    word: str,
    request: Request,
    guild=Depends(get_authorized_guild),
    _=Depends(require_csrf),
):
    await request.app.state.db.execute(
        "DELETE FROM automod_words WHERE guild_id=? AND lower(word)=lower(?)", (guild_id, word[:64])
    )
    return {"ok": True, "word": word}


@router.post("/{guild_id}/automod/words/delete")
async def automod_remove_word_body(
    guild_id: int,
    payload: dict[str, Any],
    request: Request,
    guild=Depends(get_authorized_guild),
    _=Depends(require_csrf),
):
    word = str(payload.get("word") or "").strip()
    if not word:
        raise HTTPException(status_code=400, detail="word is required")
    await request.app.state.db.execute(
        "DELETE FROM automod_words WHERE guild_id=? AND lower(word)=lower(?)", (guild_id, word[:64])
    )
    return {"ok": True, "word": word}


async def _add_whitelist(request: Request, guild_id: int, kind: str, target_id: int) -> None:
    db = request.app.state.db
    if kind == "roles":
        await get_role_or_404(request, guild_id, target_id)
        await db.execute(
            "INSERT OR IGNORE INTO automod_whitelist_roles(guild_id, role_id) VALUES(?,?)",
            (guild_id, target_id),
        )
    elif kind == "channels":
        channel = await get_channel_from_guild(request, guild_id, target_id)
        if channel.get("type") not in (TEXT_CHANNEL_TYPES | VOICE_CHANNEL_TYPES):
            raise HTTPException(status_code=400, detail="Choose a text or voice channel")
        await db.execute(
            "INSERT OR IGNORE INTO automod_whitelist_channels(guild_id, channel_id) VALUES(?,?)",
            (guild_id, target_id),
        )
    else:
        raise HTTPException(status_code=400, detail="Invalid whitelist type")


async def _remove_whitelist(request: Request, guild_id: int, kind: str, target_id: int) -> None:
    db = request.app.state.db
    if kind == "roles":
        await db.execute(
            "DELETE FROM automod_whitelist_roles WHERE guild_id=? AND role_id=?", (guild_id, target_id)
        )
    elif kind == "channels":
        await db.execute(
            "DELETE FROM automod_whitelist_channels WHERE guild_id=? AND channel_id=?",
            (guild_id, target_id),
        )
    else:
        raise HTTPException(status_code=400, detail="Invalid whitelist type")


@router.post("/{guild_id}/automod/whitelist/roles")
async def add_wl_role(
    guild_id: int,
    payload: dict[str, Any],
    request: Request,
    guild=Depends(get_authorized_guild),
    _=Depends(require_csrf),
):
    role_id = parse_id(payload.get("role_id"), "role_id")
    await _add_whitelist(request, guild_id, "roles", role_id)
    return {"ok": True, "role_id": str(role_id)}


@router.delete("/{guild_id}/automod/whitelist/roles/{role_id}")
async def remove_wl_role(
    guild_id: int,
    role_id: int,
    request: Request,
    guild=Depends(get_authorized_guild),
    _=Depends(require_csrf),
):
    await _remove_whitelist(request, guild_id, "roles", role_id)
    return {"ok": True}


@router.post("/{guild_id}/automod/whitelist/channels")
async def add_wl_channel(
    guild_id: int,
    payload: dict[str, Any],
    request: Request,
    guild=Depends(get_authorized_guild),
    _=Depends(require_csrf),
):
    channel_id = parse_id(payload.get("channel_id"), "channel_id")
    await _add_whitelist(request, guild_id, "channels", channel_id)
    return {"ok": True, "channel_id": str(channel_id)}


@router.delete("/{guild_id}/automod/whitelist/channels/{channel_id}")
async def remove_wl_channel(
    guild_id: int,
    channel_id: int,
    request: Request,
    guild=Depends(get_authorized_guild),
    _=Depends(require_csrf),
):
    await _remove_whitelist(request, guild_id, "channels", channel_id)
    return {"ok": True}
