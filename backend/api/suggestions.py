from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request

from backend.security.deps import require_csrf
from backend.security.guild import get_authorized_guild
from backend.utils.rest_helpers import parse_bool

router = APIRouter(prefix="/suggestions", tags=["suggestions"])

STATUS_META = {
    "pending": ("🟡 Pending", 0xF5B041),
    "approved": ("✅ Approved", 0x2ECC71),
    "denied": ("❌ Denied", 0xFF5D6C),
    "considered": ("🔎 Considered", 0x5B7CFA),
}


def _suggestion_rows(rows: list[Any]) -> list[dict[str, Any]]:
    out = []
    for row in rows:
        data = dict(row)
        data["id"] = int(data["id"])
        for key in ("guild_id", "channel_id", "message_id", "author_id", "reviewed_by"):
            data[key] = str(data[key]) if data.get(key) is not None else None
        data["upvotes"] = int(data.get("upvotes") or 0)
        data["downvotes"] = int(data.get("downvotes") or 0)
        out.append(data)
    return out


async def _get_suggestion(request: Request, guild_id: int, suggestion_id: int) -> Any:
    row = await request.app.state.db.fetchone(
        "SELECT * FROM suggestions WHERE guild_id=? AND id=?", (guild_id, suggestion_id)
    )
    if not row:
        raise HTTPException(status_code=404, detail="Suggestion not found")
    return row


async def _vote_counts(request: Request, suggestion_id: int) -> tuple[int, int]:
    db = request.app.state.db
    up = await db.fetchone(
        "SELECT COUNT(*) AS c FROM suggestion_votes WHERE suggestion_id=? AND vote=1", (suggestion_id,)
    )
    down = await db.fetchone(
        "SELECT COUNT(*) AS c FROM suggestion_votes WHERE suggestion_id=? AND vote=-1", (suggestion_id,)
    )
    return (int(up["c"]) if up else 0, int(down["c"]) if down else 0)


def _suggestion_embed(
    *,
    content: str,
    author_id: int,
    status: str,
    up: int,
    down: int,
    reason: str | None = None,
    reviewer_id: int | None = None,
) -> dict[str, Any]:
    label, color = STATUS_META.get(status, (status, 0x2B2D7F))
    fields = [
        {"name": "Author", "value": f"<@{author_id}>", "inline": True},
        {"name": "Status", "value": label, "inline": True},
        {"name": "Votes", "value": f"👍 {up} | 👎 {down}", "inline": True},
    ]
    if reason:
        fields.append({"name": "Staff Note", "value": reason[:1000], "inline": False})
    if reviewer_id:
        fields.append({"name": "Reviewed By", "value": f"<@{reviewer_id}>", "inline": True})
    return {
        "title": "💡 Suggestion",
        "description": content[:4000],
        "color": color,
        "fields": fields,
        "footer": {"text": "ᴘʀɪᴍᴇ ɢᴇɴᴇʀᴀᴛɪᴏɴ ᴀssɪsᴛᴀɴᴛ • Suggestion"},
    }


@router.get("/{guild_id}")
async def list_suggestions(
    guild_id: int,
    request: Request,
    status: str = "",
    guild=Depends(get_authorized_guild),
):
    db = request.app.state.db
    base = (
        "SELECT s.*, "
        "(SELECT COUNT(*) FROM suggestion_votes v WHERE v.suggestion_id=s.id AND v.vote=1) AS upvotes, "
        "(SELECT COUNT(*) FROM suggestion_votes v WHERE v.suggestion_id=s.id AND v.vote=-1) AS downvotes "
        "FROM suggestions s WHERE s.guild_id=?"
    )
    status = (status or "").strip().lower()
    if status in STATUS_META:
        rows = await db.fetchall(base + " AND s.status=? ORDER BY s.id DESC LIMIT 200", (guild_id, status))
    else:
        rows = await db.fetchall(base + " ORDER BY s.id DESC LIMIT 200", (guild_id,))
    counts = await db.fetchall(
        "SELECT status, COUNT(*) AS c FROM suggestions WHERE guild_id=? GROUP BY status", (guild_id,)
    )
    by_status = {str(r["status"]): int(r["c"]) for r in counts}
    return {
        "suggestions": _suggestion_rows(rows),
        "counts": {k: by_status.get(k, 0) for k in STATUS_META},
        "total": sum(by_status.values()),
    }


@router.post("/{guild_id}/{suggestion_id}/review")
async def review_suggestion(
    guild_id: int,
    suggestion_id: int,
    payload: dict[str, Any],
    request: Request,
    guild=Depends(get_authorized_guild),
    session=Depends(require_csrf),
):
    new_status = str(payload.get("status") or "").strip().lower()
    if new_status not in STATUS_META:
        raise HTTPException(status_code=400, detail="status must be pending, approved, denied, or considered")
    reason_raw = payload.get("reason")
    reason = str(reason_raw).strip()[:1000] if reason_raw is not None else None
    reason = reason or None
    notify = parse_bool(payload["notify"], "notify") if "notify" in payload else True

    db = request.app.state.db
    row = await _get_suggestion(request, guild_id, suggestion_id)
    if new_status == "pending":
        cur = await db.execute(
            "UPDATE suggestions SET status=?, reason=NULL, reviewed_by=NULL, reviewed_at=NULL "
            "WHERE guild_id=? AND id=?",
            (new_status, guild_id, suggestion_id),
        )
    else:
        cur = await db.execute(
            "UPDATE suggestions SET status=?, reason=?, reviewed_by=?, reviewed_at=? "
            "WHERE guild_id=? AND id=?",
            (new_status, reason, session.user_id, datetime.now(UTC).isoformat(), guild_id, suggestion_id),
        )
    if getattr(cur, "rowcount", 1) == 0:
        raise HTTPException(status_code=404, detail="Suggestion not found")

    up, down = await _vote_counts(request, suggestion_id)
    reviewer_id = session.user_id if new_status != "pending" else None
    # Keep the public suggestion post in sync (best effort if message was deleted).
    msg_updated = False
    if row["channel_id"] and row["message_id"]:
        try:
            await request.app.state.discord.edit_message(
                int(row["channel_id"]),
                int(row["message_id"]),
                {
                    "embeds": [
                        _suggestion_embed(
                            content=row["content"],
                            author_id=int(row["author_id"]),
                            status=new_status,
                            up=up,
                            down=down,
                            reason=reason if new_status != "pending" else None,
                            reviewer_id=reviewer_id,
                        )
                    ],
                    "components": [
                        {
                            "type": 1,
                            "components": [
                                {
                                    "type": 2,
                                    "style": 3,
                                    "label": "Upvote",
                                    "emoji": {"name": "👍"},
                                    "custom_id": "pg:suggest:up",
                                },
                                {
                                    "type": 2,
                                    "style": 4,
                                    "label": "Downvote",
                                    "emoji": {"name": "👎"},
                                    "custom_id": "pg:suggest:down",
                                },
                            ],
                        }
                    ],
                },
            )
            msg_updated = True
        except HTTPException:
            msg_updated = False

    # Notify the author via DM (best effort; Discord may block DMs).
    dm_sent = False
    if new_status != "pending" and notify:
        label, _ = STATUS_META[new_status]
        text = f"Your suggestion in **{guild.get('name', 'the server')}** was marked **{label}**."
        if reason:
            text += f"\nStaff note: {reason}"
        try:
            dm = await request.app.state.discord.create_dm(int(row["author_id"]))
            await request.app.state.discord.send_message(int(dm["id"]), {"content": text[:2000]})
            dm_sent = True
        except Exception:
            dm_sent = False

    updated = await db.fetchone(
        "SELECT s.*, "
        "(SELECT COUNT(*) FROM suggestion_votes v WHERE v.suggestion_id=s.id AND v.vote=1) AS upvotes, "
        "(SELECT COUNT(*) FROM suggestion_votes v WHERE v.suggestion_id=s.id AND v.vote=-1) AS downvotes "
        "FROM suggestions s WHERE s.guild_id=? AND s.id=?",
        (guild_id, suggestion_id),
    )
    return {
        "ok": True,
        "suggestion": _suggestion_rows([updated])[0] if updated else None,
        "message_updated": msg_updated,
        "dm_sent": dm_sent,
    }


@router.delete("/{guild_id}/{suggestion_id}")
async def delete_suggestion(
    guild_id: int,
    suggestion_id: int,
    request: Request,
    guild=Depends(get_authorized_guild),
    _=Depends(require_csrf),
):
    row = await _get_suggestion(request, guild_id, suggestion_id)
    db = request.app.state.db
    async with db.transaction() as tx:
        await tx.execute(
            "DELETE FROM suggestion_votes WHERE suggestion_id IN "
            "(SELECT id FROM suggestions WHERE guild_id=? AND id=?)",
            (guild_id, suggestion_id),
        )
        cur = await tx.execute(
            "DELETE FROM suggestions WHERE guild_id=? AND id=?", (guild_id, suggestion_id)
        )
        if getattr(cur, "rowcount", 1) == 0:
            raise HTTPException(status_code=404, detail="Suggestion not found")
    message_deleted = False
    if row["channel_id"] and row["message_id"]:
        try:
            await request.app.state.discord.delete_message(
                int(row["channel_id"]), int(row["message_id"]), reason="PRIME CONTROL: suggestion removed"
            )
            message_deleted = True
        except HTTPException:
            message_deleted = False
    return {"ok": True, "message_deleted": message_deleted}
