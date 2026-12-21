from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request

from backend.config import web_settings
from backend.security.deps import require_csrf
from backend.security.guild import get_authorized_guild
from backend.security.sessions import Session
from backend.utils.rest_helpers import get_bot_member, parse_id

router = APIRouter(prefix="/moderation", tags=["moderation"])


def _case_row(row: Any) -> dict[str, Any]:
    data = dict(row)
    data["id"] = int(data["id"])
    data["case_id"] = data["id"]
    data["guild_id"] = str(data["guild_id"])
    for key in ("user_id", "moderator_id"):
        data[key] = str(data[key]) if data.get(key) is not None else None
    return data


def _warning_row(row: Any) -> dict[str, Any]:
    data = dict(row)
    data["id"] = int(data["id"])
    data["guild_id"] = str(data["guild_id"])
    for key in ("user_id", "moderator_id"):
        data[key] = str(data[key]) if data.get(key) is not None else None
    data["active"] = int(data.get("active") or 0)
    return data


@router.get("/{guild_id}/cases")
async def mod_cases(guild_id: int, request: Request, limit: int = 50, guild=Depends(get_authorized_guild)):
    limit = max(1, min(200, limit))
    rows = await request.app.state.db.fetchall(
        "SELECT * FROM mod_cases WHERE guild_id=? ORDER BY id DESC LIMIT ?",
        (guild_id, limit),
    )
    total = await request.app.state.db.fetchone(
        "SELECT COUNT(*) AS c FROM mod_cases WHERE guild_id=?", (guild_id,)
    )
    return {"cases": [_case_row(r) for r in rows], "total": int(total["c"]) if total else 0}


@router.get("/{guild_id}/warnings/{user_id}")
async def warnings(guild_id: int, user_id: int, request: Request, guild=Depends(get_authorized_guild)):
    rows = await request.app.state.db.get_warnings(guild_id, user_id)
    return {"warnings": [_warning_row(r) for r in rows]}


@router.delete("/{guild_id}/warnings/{warning_id}")
async def clear_warning(
    guild_id: int,
    warning_id: int,
    request: Request,
    guild=Depends(get_authorized_guild),
    session: Session = Depends(require_csrf),
):
    db = request.app.state.db
    row = await db.fetchone(
        "SELECT * FROM warnings WHERE guild_id=? AND id=? AND active=1", (guild_id, warning_id)
    )
    if not row:
        raise HTTPException(status_code=404, detail="Active warning not found")
    ok = await db.clear_warning(guild_id, warning_id)
    if not ok:
        raise HTTPException(status_code=404, detail="Active warning not found")
    case_id = await db.add_mod_case(
        guild_id,
        int(row["user_id"]) if row["user_id"] is not None else None,
        session.user_id,
        "clear-warning",
        f"Cleared warning #{warning_id}: {row['reason'] or 'No reason recorded'}",
    )
    return {"ok": True, "case_id": case_id}


@router.post("/{guild_id}/action")
async def moderation_action(
    guild_id: int,
    payload: dict[str, Any],
    request: Request,
    guild=Depends(get_authorized_guild),
    session: Session = Depends(require_csrf),
):
    action = str(payload.get("action") or "").strip().lower()
    user_id = parse_id(payload.get("user_id"), "user_id")
    reason = str(payload.get("reason") or "No reason provided").strip()[:512] or "No reason provided"
    supported = {"kick", "ban", "unban", "timeout", "untimeout", "warn"}
    if action not in supported:
        raise HTTPException(status_code=400, detail="Unsupported action")

    db = request.app.state.db
    api = request.app.state.discord
    runtime = request.app.state.runtime
    bot_id = int((runtime.bot_user or {}).get("id") or 0)
    owner_id = web_settings.owner_discord_id or 0
    if user_id in {bot_id, owner_id} and action not in {"warn"}:
        raise HTTPException(status_code=403, detail="Refusing to moderate the bot or dashboard owner")

    # Hierarchy / safety checks for actions against guild members.
    if action in {"kick", "ban", "timeout"}:
        guild_owner_id = str(guild.get("owner_id") or "")
        if guild_owner_id and str(user_id) == guild_owner_id:
            raise HTTPException(status_code=403, detail="Cannot moderate the server owner")
        try:
            target = await api.get_member(guild_id, user_id)
        except HTTPException:
            if action == "ban":
                target = None  # Bans may target users who are not currently in the server.
            else:
                raise HTTPException(status_code=404, detail="Member not found in this server")
        if target is not None:
            try:
                bot_member = await get_bot_member(request, guild_id)
                roles = await api.get_guild_roles(guild_id)
                role_pos = {str(r.get("id")): int(r.get("position") or 0) for r in roles}
                bot_top = max((role_pos.get(str(rid), 0) for rid in (bot_member.get("roles") or [])), default=0)
                target_top = max((role_pos.get(str(rid), 0) for rid in (target.get("roles") or [])), default=0)
                if target_top >= bot_top:
                    raise HTTPException(status_code=403, detail="I cannot moderate this member due to role hierarchy")
            except HTTPException:
                raise
            except Exception:
                # If presence/hierarchy cannot be resolved, let Discord surface the real error.
                pass

    timeout_minutes = 10
    delete_seconds = 0
    if action == "timeout":
        try:
            timeout_minutes = int(payload.get("minutes") or 10)
        except Exception:
            raise HTTPException(status_code=400, detail="minutes must be a number")
        if not 1 <= timeout_minutes <= 40320:
            raise HTTPException(status_code=400, detail="Timeout minutes must be between 1 and 40320 (28 days)")
    if action == "ban":
        try:
            delete_seconds = max(0, min(604800, int(payload.get("delete_seconds") or 0)))
        except Exception:
            raise HTTPException(status_code=400, detail="delete_seconds must be a number")

    warning_id: int | None = None
    try:
        if action == "kick":
            await api.kick_member(guild_id, user_id, reason=f"PRIME CONTROL: {reason}")
        elif action == "ban":
            await api.ban_member(guild_id, user_id, reason=f"PRIME CONTROL: {reason}", delete_seconds=delete_seconds)
        elif action == "unban":
            await api.unban_member(guild_id, user_id, reason=f"PRIME CONTROL: {reason}")
        elif action == "timeout":
            until = (datetime.now(UTC) + timedelta(minutes=timeout_minutes)).isoformat()
            await api.patch_member(
                guild_id, user_id, {"communication_disabled_until": until}, reason=f"PRIME CONTROL: {reason}"
            )
        elif action == "untimeout":
            await api.patch_member(
                guild_id, user_id, {"communication_disabled_until": None}, reason=f"PRIME CONTROL: {reason}"
            )
        elif action == "warn":
            cur = await db.execute(
                "INSERT INTO warnings (guild_id, user_id, moderator_id, reason, created_at, active) "
                "VALUES (?, ?, ?, ?, ?, 1)",
                (guild_id, user_id, session.user_id, reason, datetime.now(UTC).isoformat()),
            )
            warning_id = int(cur.lastrowid)
    except HTTPException:
        raise
    except Exception as e:
        detail = getattr(e, "detail", None) or str(e)
        raise HTTPException(status_code=400, detail=f"Action failed: {detail}")

    extra = {"minutes": timeout_minutes} if action == "timeout" else None
    if action == "ban" and delete_seconds:
        extra = {"delete_message_seconds": delete_seconds}
    case_id = await db.add_mod_case(guild_id, user_id, session.user_id, action, reason, extra)
    result: dict[str, Any] = {"ok": True, "case_id": case_id, "action": action, "user_id": str(user_id)}
    if warning_id is not None:
        result["warning_id"] = warning_id
    return result
