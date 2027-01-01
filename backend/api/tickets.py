from __future__ import annotations

import re
from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request

from backend.security.deps import require_csrf
from backend.security.guild import get_authorized_guild
from backend.security.sessions import Session
from backend.utils.rest_helpers import (
    PERM_ATTACH_FILES,
    PERM_EMBED_LINKS,
    PERM_READ_MESSAGE_HISTORY,
    PERM_SEND_MESSAGES,
    PERM_VIEW_CHANNEL,
    TEXT_CHANNEL_TYPES,
    get_channel_from_guild,
    parse_id,
)

router = APIRouter(prefix="/tickets", tags=["tickets"])

OWNER_CLOSED_ALLOW = PERM_VIEW_CHANNEL | PERM_READ_MESSAGE_HISTORY
OWNER_OPEN_ALLOW = PERM_VIEW_CHANNEL | PERM_READ_MESSAGE_HISTORY | PERM_SEND_MESSAGES | PERM_EMBED_LINKS | PERM_ATTACH_FILES
SEND_BITS = PERM_SEND_MESSAGES | PERM_EMBED_LINKS | PERM_ATTACH_FILES
TRANSCRIPT_MAX_PAGES = 50  # 50 * 100 = 5,000 messages


def _ticket_dict(row: Any) -> dict[str, Any]:
    data = dict(row)
    data["id"] = int(data.get("id"))
    data["guild_id"] = str(data["guild_id"])
    data["ticket_number"] = int(data.get("ticket_number") or 0)
    for key in ("channel_id", "owner_id", "claimed_by"):
        data[key] = str(data[key]) if data.get(key) is not None else None
    return data


async def _get_ticket(request: Request, guild_id: int, ticket_id: int) -> Any:
    row = await request.app.state.db.fetchone(
        "SELECT * FROM tickets WHERE guild_id=? AND id=?", (guild_id, ticket_id)
    )
    if not row:
        raise HTTPException(status_code=404, detail="Ticket not found")
    return row


def _owner_overwrite_bits(old_allow: int, old_deny: int, *, closed: bool) -> tuple[int, int]:
    """Adjust only the bits needed for ticket state, preserving unrelated permissions."""
    if closed:
        allow = (old_allow | OWNER_CLOSED_ALLOW) & ~SEND_BITS
        deny = (old_deny | PERM_SEND_MESSAGES) & ~OWNER_CLOSED_ALLOW
    else:
        allow = old_allow | OWNER_OPEN_ALLOW
        deny = old_deny & ~(OWNER_OPEN_ALLOW | PERM_SEND_MESSAGES)
    return allow, deny


async def _update_owner_overwrite(
    request: Request,
    channel_id: int,
    owner_id: int,
    *,
    closed: bool,
    new_name: str | None = None,
    reason: str,
) -> None:
    api = request.app.state.discord
    try:
        channel = await api.get_channel(channel_id)
    except HTTPException as exc:
        if exc.status_code == 404:
            return  # Channel was deleted; allow the local ticket state to be updated.
        raise
    overwrites = list(channel.get("permission_overwrites") or [])
    updated = False
    new_overwrites: list[dict[str, Any]] = []
    for item in overwrites:
        if not isinstance(item, dict):
            continue
        if str(item.get("type")) == "1" and str(item.get("id")) == str(owner_id):
            try:
                old_allow = int(item.get("allow") or 0)
                old_deny = int(item.get("deny") or 0)
            except (TypeError, ValueError):
                old_allow = old_deny = 0
            allow, deny = _owner_overwrite_bits(old_allow, old_deny, closed=closed)
            new_overwrites.append({**item, "allow": str(allow), "deny": str(deny)})
            updated = True
        else:
            new_overwrites.append(item)
    if not updated:
        allow, deny = _owner_overwrite_bits(0, 0, closed=closed)
        new_overwrites.append({
            "id": str(owner_id),
            "type": 1,
            "allow": str(allow),
            "deny": str(deny),
        })
    payload: dict[str, Any] = {"permission_overwrites": new_overwrites}
    if new_name:
        payload["name"] = new_name
    await api.patch_channel(channel_id, payload, reason=reason)


@router.get("/{guild_id}")
async def list_tickets(
    guild_id: int,
    request: Request,
    status: str = "",
    limit: int = 100,
    guild=Depends(get_authorized_guild),
):
    limit = max(1, min(200, limit))
    status = (status or "").strip().lower()
    db = request.app.state.db
    if status in {"open", "closed"}:
        rows = await db.fetchall(
            "SELECT * FROM tickets WHERE guild_id=? AND status=? ORDER BY id DESC LIMIT ?",
            (guild_id, status, limit),
        )
    else:
        rows = await db.fetchall(
            "SELECT * FROM tickets WHERE guild_id=? ORDER BY id DESC LIMIT ?", (guild_id, limit)
        )
    open_count = await db.fetchone("SELECT COUNT(*) AS c FROM tickets WHERE guild_id=? AND status='open'", (guild_id,))
    total = await db.fetchone("SELECT COUNT(*) AS c FROM tickets WHERE guild_id=?", (guild_id,))
    return {
        "tickets": [_ticket_dict(r) for r in rows],
        "open_count": int(open_count["c"]) if open_count else 0,
        "total": int(total["c"]) if total else 0,
    }


@router.post("/{guild_id}/panel")
async def post_panel(
    guild_id: int,
    payload: dict[str, Any],
    request: Request,
    guild=Depends(get_authorized_guild),
    session: Session = Depends(require_csrf),
):
    channel_id = parse_id(payload.get("channel_id"), "channel_id")
    channel = await get_channel_from_guild(request, guild_id, channel_id)
    if channel.get("type") not in TEXT_CHANNEL_TYPES:
        raise HTTPException(status_code=400, detail="Ticket panel must be posted in a text channel")
    title = str(payload.get("title") or "Support Tickets").strip()[:256] or "Support Tickets"
    description = str(payload.get("description") or "Need help? Click the button below to open a support ticket.").strip()[:4000]

    embed = {
        "title": title,
        "description": description,
        "color": 0x2B2D7F,
        "fields": [
            {
                "name": "How it works",
                "value": "• Click **Open Ticket**\n• A private channel will be created\n• Staff will assist you\n• Please be respectful and patient",
                "inline": False,
            }
        ],
        "footer": {"text": "ᴘʀɪᴍᴇ ɢᴇɴᴇʀᴀᴛɪᴏɴ ᴀssɪsᴛᴀɴᴛ • Ticket System"},
    }
    components = [
        {
            "type": 1,
            "components": [
                {
                    "type": 2,
                    "style": 1,
                    "label": "Open Ticket",
                    "emoji": {"name": "🎫"},
                    "custom_id": "pg:ticket:open",
                }
            ],
        }
    ]
    msg = await request.app.state.discord.send_message(channel_id, {"embeds": [embed], "components": components})
    message_id = int(msg["id"])
    db = request.app.state.db
    try:
        await db.set_guild_settings(
            guild_id,
            {
                "ticket_panel_channel_id": channel_id,
                "ticket_panel_message_id": message_id,
            },
        )
    except Exception:
        # Avoid leaving an orphaned panel message when the settings write fails.
        try:
            await request.app.state.discord.delete_message(
                channel_id, message_id, reason="PRIME CONTROL: panel save failed"
            )
        except Exception:
            pass
        raise
    return {"ok": True, "message_id": str(message_id), "channel_id": str(channel_id), "channel_name": channel.get("name")}


@router.post("/{guild_id}/{ticket_id}/claim")
async def claim_ticket(
    guild_id: int,
    ticket_id: int,
    request: Request,
    guild=Depends(get_authorized_guild),
    session: Session = Depends(require_csrf),
):
    row = await _get_ticket(request, guild_id, ticket_id)
    if row["status"] != "open":
        raise HTTPException(status_code=400, detail="Closed tickets cannot be claimed")
    current = row["claimed_by"]
    if current and int(current) != int(session.user_id):
        raise HTTPException(status_code=409, detail=f"Already claimed by <@{current}>")
    db = request.app.state.db
    # Conditional UPDATE prevents two staff members claiming the ticket at once.
    cur = await db.execute(
        "UPDATE tickets SET claimed_by=? WHERE guild_id=? AND id=? AND status='open' "
        "AND (claimed_by IS NULL OR claimed_by=?)",
        (session.user_id, guild_id, ticket_id, session.user_id),
    )
    if getattr(cur, "rowcount", 1) == 0:
        fresh = await _get_ticket(request, guild_id, ticket_id)
        if fresh["status"] != "open":
            raise HTTPException(status_code=400, detail="Closed tickets cannot be claimed")
        if fresh["claimed_by"] and int(fresh["claimed_by"]) != int(session.user_id):
            raise HTTPException(status_code=409, detail=f"Already claimed by <@{fresh['claimed_by']}>")
    return {"ok": True, "claimed_by": str(session.user_id)}


@router.post("/{guild_id}/{ticket_id}/close")
async def close_ticket(
    guild_id: int,
    ticket_id: int,
    request: Request,
    guild=Depends(get_authorized_guild),
    session: Session = Depends(require_csrf),
):
    row = await _get_ticket(request, guild_id, ticket_id)
    if row["status"] == "closed":
        raise HTTPException(status_code=400, detail="Ticket is already closed")
    channel_id = int(row["channel_id"])
    owner_id = int(row["owner_id"])
    number = int(row["ticket_number"])
    await _update_owner_overwrite(
        request,
        channel_id,
        owner_id,
        closed=True,
        new_name=f"closed-{number:04d}",
        reason="PRIME CONTROL: close ticket",
    )
    try:
        await request.app.state.discord.send_message(
            channel_id,
            {
                "embeds": [{
                    "title": "Ticket Closed",
                    "description": f"Closed by <@{session.user_id}> via PRIME CONTROL.",
                    "color": 0x2ECC71,
                }]
            },
        )
    except HTTPException:
        pass
    cur = await request.app.state.db.execute(
        "UPDATE tickets SET status='closed', closed_at=? WHERE guild_id=? AND id=? AND status='open'",
        (datetime.now(UTC).isoformat(), guild_id, ticket_id),
    )
    if getattr(cur, "rowcount", 1) == 0:
        raise HTTPException(status_code=409, detail="Ticket was already closed")
    return {"ok": True, "status": "closed"}


@router.post("/{guild_id}/{ticket_id}/reopen")
async def reopen_ticket(
    guild_id: int,
    ticket_id: int,
    request: Request,
    guild=Depends(get_authorized_guild),
    session: Session = Depends(require_csrf),
):
    row = await _get_ticket(request, guild_id, ticket_id)
    if row["status"] != "closed":
        raise HTTPException(status_code=400, detail="Ticket is not closed")
    channel_id = int(row["channel_id"])
    owner_id = int(row["owner_id"])
    number = int(row["ticket_number"])
    await _update_owner_overwrite(
        request,
        channel_id,
        owner_id,
        closed=False,
        new_name=f"ticket-{number:04d}",
        reason="PRIME CONTROL: reopen ticket",
    )
    cur = await request.app.state.db.execute(
        "UPDATE tickets SET status='open', closed_at=NULL WHERE guild_id=? AND id=? AND status='closed'",
        (guild_id, ticket_id),
    )
    if getattr(cur, "rowcount", 1) == 0:
        raise HTTPException(status_code=409, detail="Ticket was already reopened")
    try:
        await request.app.state.discord.send_message(
            channel_id,
            {
                "embeds": [{
                    "title": "Ticket Reopened",
                    "description": f"Reopened by <@{session.user_id}> via PRIME CONTROL.",
                    "color": 0x2B2D7F,
                }]
            },
        )
    except HTTPException:
        pass
    return {"ok": True, "status": "open"}


@router.get("/{guild_id}/{ticket_id}/transcript")
async def ticket_transcript(
    guild_id: int,
    ticket_id: int,
    request: Request,
    guild=Depends(get_authorized_guild),
):
    row = await _get_ticket(request, guild_id, ticket_id)
    api = request.app.state.discord
    messages: list[dict[str, Any]] = []
    before = None
    truncated = False
    for page in range(TRANSCRIPT_MAX_PAGES):
        batch = await api.get_messages(int(row["channel_id"]), limit=100, before=before)
        if not isinstance(batch, list) or not batch:
            break
        messages.extend(batch)
        if len(batch) < 100:
            break
        last_id = str(batch[-1].get("id") or "")
        if not last_id or last_id == before:
            break
        if page == TRANSCRIPT_MAX_PAGES - 1:
            truncated = True
            break
        before = last_id
    messages.reverse()
    lines = [
        f"Transcript for ticket #{int(row['ticket_number']):04d}",
        f"Guild ID: {guild_id}",
        f"Channel ID: {row['channel_id']}",
        f"Owner ID: {row['owner_id']}",
        f"Status: {row['status']}",
        f"Generated: {datetime.now(UTC).isoformat()}",
    ]
    if truncated:
        lines.append(f"NOTE: Transcript truncated to the most recent {TRANSCRIPT_MAX_PAGES * 100} messages.")
    lines.append("=" * 60)
    for msg in messages:
        author = msg.get("author") or {}
        ts = str(msg.get("timestamp") or "")[:19].replace("T", " ")
        content = msg.get("content") or ""
        lines.append(f"[{ts}] {author.get('username', 'Unknown')} ({author.get('id', '?')}): {content}")
        for att in msg.get("attachments") or []:
            lines.append(f"  Attachment: {att.get('url')}")
        for emb in msg.get("embeds") or []:
            title = emb.get("title") or ""
            desc = emb.get("description") or ""
            if title or desc:
                lines.append(f"  [Embed] {title} {desc[:300]}".rstrip())
    safe_num = re.sub(r"[^0-9]", "", str(row["ticket_number"])) or str(ticket_id)
    return {
        "filename": f"ticket-{int(safe_num):04d}.txt",
        "transcript": "\n".join(lines),
        "message_count": len(messages),
        "truncated": truncated,
    }
