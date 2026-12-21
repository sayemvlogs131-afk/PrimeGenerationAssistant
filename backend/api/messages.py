from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request

from backend.security.deps import require_csrf
from backend.security.guild import get_authorized_guild

router = APIRouter(prefix="/messages", tags=["messages"])


@router.post("/{guild_id}/announce")
async def announce(guild_id: int, payload: dict[str, Any], request: Request, guild=Depends(get_authorized_guild), _=Depends(require_csrf)):
    channel_id = int(payload.get("channel_id") or 0)
    content = (payload.get("content") or "").strip()
    embed_data = payload.get("embed") or {}
    mention_everyone = bool(payload.get("mention_everyone"))
    if not channel_id:
        raise HTTPException(status_code=400, detail="channel_id is required")
    embed = None
    if embed_data:
        title = str(embed_data.get("title") or "")[:256] or None
        description = str(embed_data.get("description") or "")[:4000] or None
        color_raw = str(embed_data.get("color") or "#2B2D7F").lstrip("#")
        try:
            color = int(color_raw, 16)
        except Exception:
            color = 0x2B2D7F
        if title or description:
            embed = {"title": title, "description": description, "color": color}
            if embed_data.get("footer"): embed["footer"] = {"text": str(embed_data["footer"])[:2048]}
            if embed_data.get("image"): embed["image"] = {"url": str(embed_data["image"])}
            if embed_data.get("thumbnail"): embed["thumbnail"] = {"url": str(embed_data["thumbnail"])}
    if not content and not embed:
        raise HTTPException(status_code=400, detail="Message content or embed is required")
    body: dict[str, Any] = {"allowed_mentions": {"parse": ["users"], "roles": False, "everyone": mention_everyone}}
    if content: body["content"] = content
    if embed: body["embeds"] = [embed]
    msg = await request.app.state.discord.send_message(channel_id, body)
    return {"ok": True, "message_id": str(msg.get("id")), "channel_id": str(channel_id)}


@router.post("/{guild_id}/welcome-test")
async def welcome_test(guild_id: int, request: Request, guild=Depends(get_authorized_guild), _=Depends(require_csrf)):
    db = request.app.state.db
    s = await db.get_guild_settings(guild_id)
    channel_id = s.get("welcome_channel_id")
    if not channel_id:
        raise HTTPException(status_code=400, detail="No welcome channel configured")
    template = s.get("welcome_message") or "Welcome {user} to **{server}**! You are member **#{member_count}**."
    # Use guild info for placeholders
    name = guild.get("name") or "Server"
    member_count = guild.get("approximate_member_count") or "?"
    text = template.replace("{server}", name).replace("{member_count}", str(member_count)).replace("{user}", "Test User").replace("{username}", "Test User").replace("{user_id}", "0")
    embed = {
        "title": "Welcome (Test)",
        "description": text[:4000],
        "color": 0x2ECC71,
        "footer": {"text": "PRIME CONTROL test message"}
    }
    msg = await request.app.state.discord.send_message(int(channel_id), {"embeds": [embed]})
    return {"ok": True, "message": f"Test sent to <#{channel_id}>.", "message_id": str(msg.get("id"))}
