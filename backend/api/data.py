from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request

from backend.security.deps import require_csrf
from backend.security.guild import get_authorized_guild

router = APIRouter(prefix="/data", tags=["data"])


@router.get("/{guild_id}/tickets")
async def tickets(guild_id: int, request: Request, guild=Depends(get_authorized_guild)):
    rows = await request.app.state.db.fetchall("SELECT * FROM tickets WHERE guild_id=? ORDER BY id DESC LIMIT 100", (guild.id,))
    return {"tickets": [dict(r) for r in rows]}


@router.get("/{guild_id}/giveaways")
async def giveaways(guild_id: int, request: Request, guild=Depends(get_authorized_guild)):
    rows = await request.app.state.db.fetchall("SELECT * FROM giveaways WHERE guild_id=? ORDER BY id DESC LIMIT 100", (guild.id,))
    return {"giveaways": [dict(r) for r in rows]}


@router.get("/{guild_id}/suggestions")
async def suggestions(guild_id: int, request: Request, guild=Depends(get_authorized_guild)):
    rows = await request.app.state.db.fetchall("SELECT * FROM suggestions WHERE guild_id=? ORDER BY id DESC LIMIT 100", (guild.id,))
    return {"suggestions": [dict(r) for r in rows]}


@router.get("/{guild_id}/leveling")
async def leveling(guild_id: int, request: Request, guild=Depends(get_authorized_guild)):
    top = await request.app.state.db.fetchall("SELECT user_id, xp, level, messages FROM levels WHERE guild_id=? ORDER BY xp DESC LIMIT 50", (guild.id,))
    rewards = await request.app.state.db.fetchall("SELECT level, role_id FROM level_rewards WHERE guild_id=? ORDER BY level ASC", (guild.id,))
    return {"leaderboard": [dict(r) for r in top], "rewards": [dict(r) for r in rewards]}


@router.get("/{guild_id}/automod")
async def automod(guild_id: int, request: Request, guild=Depends(get_authorized_guild)):
    settings = await request.app.state.db.get_guild_settings(guild.id)
    words = await request.app.state.db.fetchall("SELECT word FROM automod_words WHERE guild_id=? ORDER BY word ASC", (guild.id,))
    wl_roles = await request.app.state.db.fetchall("SELECT role_id FROM automod_whitelist_roles WHERE guild_id=?", (guild.id,))
    wl_channels = await request.app.state.db.fetchall("SELECT channel_id FROM automod_whitelist_channels WHERE guild_id=?", (guild.id,))
    return {
        "settings": settings,
        "banned_words": [r["word"] for r in words],
        "whitelist_roles": [str(r["role_id"]) for r in wl_roles],
        "whitelist_channels": [str(r["channel_id"]) for r in wl_channels],
    }


@router.post("/{guild_id}/automod/words")
async def automod_add_word(guild_id: int, payload: dict[str, Any], request: Request, guild=Depends(get_authorized_guild), _=Depends(require_csrf)):
    word = str(payload.get("word") or "").strip().lower()
    if not word:
        raise HTTPException(status_code=400, detail="word is required")
    await request.app.state.db.execute("INSERT OR IGNORE INTO automod_words(guild_id, word) VALUES(?,?)", (guild.id, word))
    return {"ok": True}


@router.delete("/{guild_id}/automod/words/{word}")
async def automod_remove_word(guild_id: int, word: str, request: Request, guild=Depends(get_authorized_guild), _=Depends(require_csrf)):
    await request.app.state.db.execute("DELETE FROM automod_words WHERE guild_id=? AND lower(word)=lower(?)", (guild.id, word))
    return {"ok": True}
