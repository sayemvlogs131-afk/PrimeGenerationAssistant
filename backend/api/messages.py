from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request

from backend.security.deps import require_csrf
from backend.security.guild import get_authorized_guild
from backend.security.sessions import Session
from backend.services.webhook_sender import send_as_member
from backend.utils.rest_helpers import (
    TEXT_CHANNEL_TYPES,
    get_channel_from_guild,
    parse_bool,
    parse_id,
)

router = APIRouter(prefix="/messages", tags=["messages"])


@router.post("/{guild_id}/announce")
async def announce(
    guild_id: int,
    payload: dict[str, Any],
    request: Request,
    guild=Depends(get_authorized_guild),
    session: Session = Depends(require_csrf),
):
    channel_id = parse_id(payload.get("channel_id"), "channel_id")

    send_as = str(payload.get("send_as") or "bot").strip().lower()
    if send_as not in {"bot", "member"}:
        raise HTTPException(status_code=400, detail="send_as must be 'bot' or 'member'")

    # Verify the channel belongs to this guild and is usable before sending.
    channel = await get_channel_from_guild(request, guild_id, channel_id)
    if channel.get("type") not in TEXT_CHANNEL_TYPES:
        raise HTTPException(status_code=400, detail="Announcements must be sent to a text channel")

    content = str(payload.get("content") or "").strip()
    if len(content) > 2000:
        raise HTTPException(status_code=400, detail="Message content must be 2000 characters or fewer")
    raw_embed = payload.get("embed")
    if raw_embed in (None, ""):
        embed_data: dict[str, Any] = {}
    elif isinstance(raw_embed, dict):
        embed_data = raw_embed
    else:
        raise HTTPException(status_code=400, detail="embed must be an object")
    mention_everyone = (
        parse_bool(payload.get("mention_everyone"), "mention_everyone")
        if "mention_everyone" in payload
        else False
    )
    embed = None
    if embed_data:
        title = str(embed_data.get("title") or "").strip()[:256] or None
        description = str(embed_data.get("description") or "").strip()[:4096] or None
        color_raw = str(embed_data.get("color") or "#2B2D7F").strip().lstrip("#")
        if not color_raw or len(color_raw) > 6 or any(ch not in "0123456789abcdefABCDEF" for ch in color_raw):
            raise HTTPException(status_code=400, detail="Invalid embed color")
        color = int(color_raw, 16)
        if not 0 <= color <= 0xFFFFFF:
            raise HTTPException(status_code=400, detail="Invalid embed color")
        if title or description:
            embed = {"color": color}
            if title:
                embed["title"] = title
            if description:
                embed["description"] = description
            if embed_data.get("footer"):
                embed["footer"] = {"text": str(embed_data["footer"])[:2048]}
            if embed_data.get("image"):
                embed["image"] = {"url": str(embed_data["image"])}
            if embed_data.get("thumbnail"):
                embed["thumbnail"] = {"url": str(embed_data["thumbnail"])}
            if embed_data.get("fields") and isinstance(embed_data["fields"], list):
                fields = []
                for f in embed_data["fields"][:25]:
                    if not isinstance(f, dict):
                        continue
                    fields.append({
                        "name": str(f.get("name") or "Field")[:256],
                        "value": str(f.get("value") or "-")[:1024],
                        "inline": bool(f.get("inline")),
                    })
                if fields:
                    embed["fields"] = fields
    if not content and not embed:
        raise HTTPException(status_code=400, detail="Message content or embed is required")

    body: dict[str, Any] = {
        "allowed_mentions": {
            "parse": ["users"] + (["everyone"] if mention_everyone else []),
            "roles": [],
        }
    }
    if content:
        body["content"] = content
    if embed:
        body["embeds"] = [embed]

    response: dict[str, Any] = {
        "ok": True,
        "channel_id": str(channel_id),
        "channel_name": channel.get("name"),
        "sent_as": send_as,
    }
    if send_as == "member":
        channel_label = f"#{channel.get('name')}" if channel.get("name") else "this channel"
        sent = await send_as_member(
            request,
            guild_id=guild_id,
            channel=channel,
            channel_label=channel_label,
            session=session,
            payload=body,
        )
        msg = sent["message"]
        response["message_id"] = str(msg.get("id"))
        response["display_name"] = sent["display_name"]
        response["avatar_url"] = sent["avatar_url"]
    else:
        msg = await request.app.state.discord.send_message(channel_id, body)
        response["message_id"] = str(msg.get("id"))
    return response


@router.post("/{guild_id}/poll")
async def create_poll(
    guild_id: int,
    payload: dict[str, Any],
    request: Request,
    guild=Depends(get_authorized_guild),
    _=Depends(require_csrf),
):
    channel_id = parse_id(payload.get("channel_id"), "channel_id")
    channel = await get_channel_from_guild(request, guild_id, channel_id)
    if channel.get("type") not in TEXT_CHANNEL_TYPES:
        raise HTTPException(status_code=400, detail="Polls must be posted in a text channel")
    question = str(payload.get("question") or "").strip()[:256]
    if not question:
        raise HTTPException(status_code=400, detail="question is required")
    raw_options = payload.get("options")
    if not isinstance(raw_options, list):
        raise HTTPException(status_code=400, detail="options must be a list")
    options = [str(o or "").strip()[:100] for o in raw_options]
    options = [o for o in options if o]
    if len(options) < 2 or len(options) > 5:
        raise HTTPException(status_code=400, detail="Provide between 2 and 5 poll options")

    keycap_emojis = ["1️⃣", "2️⃣", "3️⃣", "4️⃣", "5️⃣"]
    description = "\n".join(f"{keycap_emojis[i]}  {opt}" for i, opt in enumerate(options))
    embed = {
        "title": f"📊 {question}",
        "description": description,
        "color": 0x2B2D7F,
        "fields": [
            {
                "name": "🗳️ How to vote",
                "value": "React with the matching number below.",
                "inline": False,
            }
        ],
        "footer": {"text": "PRIME GENERATION ASSISTANT • Poll"},
    }
    msg = await request.app.state.discord.send_message(channel_id, {"embeds": [embed]})
    message_id = int(msg["id"])
    added = 0
    for i in range(len(options)):
        try:
            await request.app.state.discord.add_reaction(channel_id, message_id, keycap_emojis[i])
            added += 1
        except Exception:
            pass
    return {
        "ok": True,
        "message_id": str(message_id),
        "channel_id": str(channel_id),
        "channel_name": channel.get("name"),
        "options_count": len(options),
        "reactions_added": added,
    }


@router.post("/{guild_id}/welcome-test")
async def welcome_test(
    guild_id: int,
    request: Request,
    guild=Depends(get_authorized_guild),
    _=Depends(require_csrf),
):
    db = request.app.state.db
    s = await db.get_guild_settings(guild_id)
    channel_id = s.get("welcome_channel_id")
    if not channel_id:
        raise HTTPException(status_code=400, detail="No welcome channel configured")
    channel = await get_channel_from_guild(request, guild_id, int(channel_id))
    if channel.get("type") not in TEXT_CHANNEL_TYPES:
        raise HTTPException(status_code=400, detail="Welcome channel must be a text channel")
    template = s.get("welcome_message") or "Welcome {user} to **{server}**! You are member **#{member_count}**."
    name = guild.get("name") or "Server"
    member_count = guild.get("approximate_member_count") or "?"
    text = (
        template.replace("{server}", name)
        .replace("{member_count}", str(member_count))
        .replace("{user}", "Test User")
        .replace("{username}", "Test User")
        .replace("{user_id}", "0")
    )
    embed = {
        "title": "Welcome (Test)",
        "description": text[:4000],
        "color": 0x2ECC71,
        "footer": {"text": "PRIME CONTROL test message"},
    }
    msg = await request.app.state.discord.send_message(int(channel_id), {"embeds": [embed]})
    return {"ok": True, "message": f"Test sent to <#{channel_id}>.", "message_id": str(msg.get("id"))}


@router.post("/{guild_id}/farewell-test")
async def farewell_test(
    guild_id: int,
    request: Request,
    guild=Depends(get_authorized_guild),
    _=Depends(require_csrf),
):
    db = request.app.state.db
    s = await db.get_guild_settings(guild_id)
    channel_id = s.get("farewell_channel_id")
    if not channel_id:
        raise HTTPException(status_code=400, detail="No goodbye channel configured")
    channel = await get_channel_from_guild(request, guild_id, int(channel_id))
    if channel.get("type") not in TEXT_CHANNEL_TYPES:
        raise HTTPException(status_code=400, detail="Farewell channel must be a text channel")
    template = s.get("farewell_message") or "{username} left **{server}**."
    name = guild.get("name") or "Server"
    member_count = guild.get("approximate_member_count") or "?"
    text = (
        template.replace("{server}", name)
        .replace("{member_count}", str(member_count))
        .replace("{user}", "Test User")
        .replace("{username}", "Test User")
        .replace("{user_id}", "0")
    )
    embed = {
        "title": "Goodbye (Test)",
        "description": text[:4000],
        "color": 0xE67E22,
        "footer": {"text": "PRIME CONTROL test message"},
    }
    msg = await request.app.state.discord.send_message(int(channel_id), {"embeds": [embed]})
    return {"ok": True, "message": f"Test sent to <#{channel_id}>.", "message_id": str(msg.get("id"))}
