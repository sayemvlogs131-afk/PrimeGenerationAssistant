from __future__ import annotations

import re
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request

from backend.security.deps import require_csrf
from backend.security.guild import get_authorized_guild
from backend.utils.rest_helpers import (
    TEXT_CHANNEL_TYPES,
    assert_role_manageable,
    get_channel_from_guild,
    parse_id,
)

router = APIRouter(prefix="/reaction-roles", tags=["reaction_roles"])

STYLE_MAP = {"primary": 1, "secondary": 2, "success": 3, "danger": 4}
CUSTOM_EMOJI_RE = re.compile(r"^<(a?):([A-Za-z0-9_]+):(\d+)>$")
MAX_PANEL_ROLES = 25


def _style_value(raw: Any) -> str:
    value = str(raw or "secondary").strip().lower()
    return value if value in STYLE_MAP else "secondary"


def _emoji_payload(raw: Any) -> dict[str, Any] | None:
    if raw is None:
        return None
    value = str(raw).strip()
    if not value:
        return None
    m = CUSTOM_EMOJI_RE.match(value)
    if m:
        return {"name": m.group(2), "id": m.group(3), "animated": bool(m.group(1))}
    value = value.strip(":")
    if not value:
        return None
    if len(value) > 64:
        raise HTTPException(status_code=400, detail="Emoji name must be 64 characters or fewer")
    return {"name": value}


def _clean_emoji(raw: Any) -> str | None:
    """Validate an emoji before storing it (never truncate custom tags)."""
    if raw is None:
        return None
    value = str(raw).strip()
    if not value:
        return None
    if len(value) > 200:
        raise HTTPException(status_code=400, detail="Emoji value is too long")
    m = CUSTOM_EMOJI_RE.match(value)
    if m:
        if len(m.group(2)) > 64:
            raise HTTPException(status_code=400, detail="Emoji name must be 64 characters or fewer")
        return value
    stripped = value.strip(":")
    if not stripped:
        return None
    if any(ch.isspace() for ch in stripped):
        raise HTTPException(status_code=400, detail="Invalid emoji")
    _emoji_payload(stripped)
    return stripped


def _stored_emoji_payload(raw: Any) -> dict[str, Any] | None:
    try:
        return _emoji_payload(raw)
    except HTTPException:
        return None


def _panel_embed(title: str, description: str) -> dict[str, Any]:
    embed: dict[str, Any] = {
        "title": title[:256] or "Role Panel",
        "description": description[:4000] or "Choose your roles below.",
        "color": 0x2B2D7F,
        "footer": {"text": "ᴘʀɪᴍᴇ ɢᴇɴᴇʀᴀᴛɪᴏɴ ᴀssɪsᴛᴀɴᴛ • Role Panel"},
    }
    return embed


def _components_for_panel(message_id: int, panel_row: Any, role_rows: list[Any]) -> list[dict[str, Any]]:
    if not role_rows:
        return []
    mode = str(panel_row["mode"] or "buttons").lower()
    if mode == "select":
        options = []
        for row in role_rows[:MAX_PANEL_ROLES]:
            opt: dict[str, Any] = {
                "label": str(row["label"] or f"Role {row['role_id']}")[:100],
                "value": str(row["role_id"]),
                "description": "Toggle this role",
            }
            emoji = _stored_emoji_payload(row["emoji"])
            if emoji:
                opt["emoji"] = emoji
            options.append(opt)
        if not options:
            return []
        return [
            {
                "type": 1,
                "components": [
                    {
                        "type": 3,
                        "custom_id": f"pg:rr:select:{message_id}",
                        "placeholder": "Choose roles to toggle",
                        "min_values": 0,
                        "max_values": len(options),
                        "options": options,
                    }
                ],
            }
        ]
    rows: list[dict[str, Any]] = []
    buttons: list[dict[str, Any]] = []
    for row in role_rows[:MAX_PANEL_ROLES]:
        btn: dict[str, Any] = {
            "type": 2,
            "style": STYLE_MAP.get(_style_value(row["style"]), 2),
            "label": str(row["label"] or f"Role {row['role_id']}")[:80],
            "custom_id": f"pg:rr:{message_id}:{row['role_id']}",
        }
        emoji = _stored_emoji_payload(row["emoji"])
        if emoji:
            btn["emoji"] = emoji
        buttons.append(btn)
        if len(buttons) == 5:
            rows.append({"type": 1, "components": buttons})
            buttons = []
    if buttons:
        rows.append({"type": 1, "components": buttons})
    return rows


async def _panel_rows(request: Request, guild_id: int, message_id: int) -> tuple[Any, list[Any]]:
    rows = await request.app.state.db.fetchall(
        "SELECT * FROM reaction_roles WHERE guild_id=? AND message_id=? ORDER BY id ASC",
        (guild_id, message_id),
    )
    panel = next((r for r in rows if int(r["role_id"]) == 0), None)
    if not panel:
        raise HTTPException(status_code=404, detail="Role panel not found")
    roles = [r for r in rows if int(r["role_id"]) != 0]
    return panel, roles


async def _edit_panel_message(
    request: Request,
    channel_id: int,
    message_id: int,
    payload: dict[str, Any],
    *,
    allow_missing: bool = False,
) -> bool:
    try:
        await request.app.state.discord.edit_message(channel_id, message_id, payload)
        return True
    except HTTPException as exc:
        if exc.status_code == 404 and allow_missing:
            return False
        if exc.status_code == 404:
            raise HTTPException(
                status_code=404,
                detail="The role panel message no longer exists in Discord",
            ) from exc
        if exc.status_code == 403:
            raise HTTPException(
                status_code=403,
                detail="I cannot edit the role panel message. Check my permissions in that channel.",
            ) from exc
        raise HTTPException(
            status_code=502,
            detail=f"Could not update the role panel message: {exc.detail}",
        ) from exc


async def _sync_message_components(request: Request, guild_id: int, message_id: int) -> None:
    panel, roles = await _panel_rows(request, guild_id, message_id)
    components = _components_for_panel(message_id, panel, roles)
    await _edit_panel_message(request, int(panel["channel_id"]), message_id, {"components": components})


async def _validate_panel_role(request: Request, guild_id: int, role_id: int) -> None:
    await assert_role_manageable(request, guild_id, role_id)


@router.get("/{guild_id}")
async def list_panels(guild_id: int, request: Request, guild=Depends(get_authorized_guild)):
    db = request.app.state.db
    rows = await db.fetchall(
        "SELECT * FROM reaction_roles WHERE guild_id=? ORDER BY message_id DESC, id ASC", (guild_id,)
    )
    channels = await request.app.state.discord.get_guild_channels(guild_id)
    channel_map = {str(c.get("id")): c for c in channels}
    roles = await request.app.state.discord.get_guild_roles(guild_id)
    role_map = {str(r.get("id")): r for r in roles}

    grouped: dict[int, dict[str, Any]] = {}
    for row in rows:
        mid = int(row["message_id"])
        panel = grouped.setdefault(
            mid,
            {
                "message_id": str(mid),
                "channel_id": str(row["channel_id"]),
                "channel_name": (channel_map.get(str(row["channel_id"])) or {}).get("name"),
                "mode": "buttons",
                "roles": [],
            },
        )
        if int(row["role_id"]) == 0:
            panel["mode"] = str(row["mode"] or "buttons")
            panel["channel_id"] = str(row["channel_id"])
            panel["channel_name"] = (channel_map.get(str(row["channel_id"])) or {}).get("name")
            continue
        rid = str(row["role_id"])
        role_obj = role_map.get(rid)
        panel["roles"].append(
            {
                "id": int(row["id"]),
                "role_id": rid,
                "label": row["label"] or "",
                "emoji": row["emoji"] or "",
                "style": _style_value(row["style"]) if panel["mode"] != "select" else "secondary",
                "exists": bool(role_obj),
                "role_name": (role_obj or {}).get("name"),
                "role_color": f"#{int((role_obj or {}).get('color') or 0):06x}",
                "managed": bool((role_obj or {}).get("managed")),
            }
        )
    panels = list(grouped.values())
    for p in panels:
        p["role_count"] = len(p["roles"])
        p["valid"] = any(r["exists"] for r in p["roles"])
    panels.sort(key=lambda p: int(p["message_id"]), reverse=True)
    return {"panels": panels}


@router.post("/{guild_id}/panels")
async def create_panel(
    guild_id: int,
    payload: dict[str, Any],
    request: Request,
    guild=Depends(get_authorized_guild),
    _=Depends(require_csrf),
):
    channel_id = parse_id(payload.get("channel_id"), "channel_id")
    channel = await get_channel_from_guild(request, guild_id, channel_id)
    if channel.get("type") not in TEXT_CHANNEL_TYPES:
        raise HTTPException(status_code=400, detail="Role panel must be posted in a text channel")
    mode = str(payload.get("mode") or "buttons").strip().lower()
    if mode not in {"buttons", "select"}:
        raise HTTPException(status_code=400, detail="mode must be buttons or select")
    title = str(payload.get("title") or "🎭 Role Panel").strip()[:256] or "🎭 Role Panel"
    description = str(payload.get("description") or "Choose your roles below.").strip()[:4000]
    raw_roles = payload.get("roles") or []
    if not isinstance(raw_roles, list):
        raise HTTPException(status_code=400, detail="roles must be a list")
    if not raw_roles:
        raise HTTPException(status_code=400, detail="Add at least one role to the panel")
    if len(raw_roles) > MAX_PANEL_ROLES:
        raise HTTPException(status_code=400, detail=f"A panel can hold at most {MAX_PANEL_ROLES} roles")
    cleaned_roles: list[dict[str, Any]] = []
    seen: set[int] = set()
    for item in raw_roles:
        if not isinstance(item, dict):
            raise HTTPException(status_code=400, detail="Each role entry must be an object")
        role_id = parse_id(item.get("role_id"), "role_id")
        if role_id in seen:
            raise HTTPException(status_code=400, detail=f"Role {role_id} is duplicated in this panel")
        seen.add(role_id)
        await _validate_panel_role(request, guild_id, role_id)
        emoji = _clean_emoji(item.get("emoji"))
        cleaned_roles.append(
            {
                "role_id": role_id,
                "label": str(item.get("label") or f"Role {role_id}").strip()[:80] or f"Role {role_id}",
                "emoji": emoji,
                "style": _style_value(item.get("style")),
            }
        )

    api = request.app.state.discord
    db = request.app.state.db
    embed = _panel_embed(title, description)
    msg = await api.send_message(channel_id, {"embeds": [embed]})
    message_id = int(msg["id"])
    try:
        async with db.transaction() as tx:
            await tx.execute(
                "INSERT INTO reaction_roles (guild_id, channel_id, message_id, role_id, emoji, label, style, mode, custom_id) "
                "VALUES (?, ?, ?, 0, NULL, '__panel__', NULL, ?, ?)",
                (guild_id, channel_id, message_id, mode, f"panel:{message_id}"),
            )
            for item in cleaned_roles:
                await tx.execute(
                    "INSERT INTO reaction_roles (guild_id, channel_id, message_id, role_id, emoji, label, style, mode, custom_id) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        guild_id,
                        channel_id,
                        message_id,
                        item["role_id"],
                        item["emoji"],
                        item["label"],
                        item["style"],
                        mode,
                        f"pg:rr:{message_id}:{item['role_id']}",
                    ),
                )
        panel, roles = await _panel_rows(request, guild_id, message_id)
        components = _components_for_panel(message_id, panel, roles)
        if components:
            await _edit_panel_message(request, channel_id, message_id, {"components": components})
    except Exception as exc:
        try:
            await db.execute("DELETE FROM reaction_roles WHERE guild_id=? AND message_id=?", (guild_id, message_id))
        except Exception:
            pass
        try:
            await api.delete_message(channel_id, message_id, reason="PRIME CONTROL: rollback failed role panel")
        except Exception:
            pass
        if isinstance(exc, HTTPException):
            raise
        raise HTTPException(status_code=400, detail=f"Failed to create role panel: {exc}")

    return {
        "ok": True,
        "message_id": str(message_id),
        "channel_id": str(channel_id),
        "channel_name": channel.get("name"),
        "mode": mode,
        "role_count": len(cleaned_roles),
    }


@router.post("/{guild_id}/panels/{message_id}/roles")
async def add_panel_role(
    guild_id: int,
    message_id: int,
    payload: dict[str, Any],
    request: Request,
    guild=Depends(get_authorized_guild),
    _=Depends(require_csrf),
):
    panel, roles = await _panel_rows(request, guild_id, message_id)
    if len(roles) >= MAX_PANEL_ROLES:
        raise HTTPException(status_code=400, detail=f"A panel can hold at most {MAX_PANEL_ROLES} roles")
    role_id = parse_id(payload.get("role_id"), "role_id")
    if any(int(r["role_id"]) == role_id for r in roles):
        raise HTTPException(status_code=409, detail="That role is already on this panel")
    await _validate_panel_role(request, guild_id, role_id)
    emoji = _clean_emoji(payload.get("emoji"))
    label = str(payload.get("label") or f"Role {role_id}").strip()[:80] or f"Role {role_id}"
    style = _style_value(payload.get("style"))
    db = request.app.state.db
    await db.execute(
        "INSERT INTO reaction_roles (guild_id, channel_id, message_id, role_id, emoji, label, style, mode, custom_id) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            guild_id,
            int(panel["channel_id"]),
            message_id,
            role_id,
            emoji,
            label,
            style,
            str(panel["mode"] or "buttons"),
            f"pg:rr:{message_id}:{role_id}",
        ),
    )
    try:
        await _sync_message_components(request, guild_id, message_id)
    except Exception:
        # Keep the saved panel consistent with what Discord actually displays.
        try:
            await db.execute(
                "DELETE FROM reaction_roles WHERE guild_id=? AND message_id=? AND role_id=?",
                (guild_id, message_id, role_id),
            )
        except Exception:
            pass
        raise
    return {"ok": True, "message_updated": True}


@router.delete("/{guild_id}/panels/{message_id}/roles/{role_id}")
async def remove_panel_role(
    guild_id: int,
    message_id: int,
    role_id: int,
    request: Request,
    guild=Depends(get_authorized_guild),
    _=Depends(require_csrf),
):
    panel, roles = await _panel_rows(request, guild_id, message_id)
    target = next((r for r in roles if int(r["role_id"]) == role_id), None)
    if target is None:
        raise HTTPException(status_code=404, detail="Role is not on this panel")
    db = request.app.state.db
    await db.execute(
        "DELETE FROM reaction_roles WHERE guild_id=? AND message_id=? AND role_id=?",
        (guild_id, message_id, role_id),
    )
    try:
        await _sync_message_components(request, guild_id, message_id)
    except Exception:
        try:
            await db.execute(
                "INSERT INTO reaction_roles (guild_id, channel_id, message_id, role_id, emoji, label, style, mode, custom_id) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    guild_id,
                    int(target["channel_id"]),
                    int(target["message_id"]),
                    int(target["role_id"]),
                    target["emoji"],
                    target["label"],
                    target["style"],
                    target["mode"],
                    target["custom_id"],
                ),
            )
        except Exception:
            pass
        raise
    return {"ok": True, "message_updated": True}


@router.delete("/{guild_id}/panels/{message_id}")
async def delete_panel(
    guild_id: int,
    message_id: int,
    request: Request,
    guild=Depends(get_authorized_guild),
    _=Depends(require_csrf),
):
    panel, _roles = await _panel_rows(request, guild_id, message_id)
    message_updated = await _edit_panel_message(
        request,
        int(panel["channel_id"]),
        message_id,
        {
            "components": [],
            "embeds": [
                {
                    "title": "🎭 Role Panel Disabled",
                    "description": "This role panel is no longer active. Contact a server admin if you need roles changed.",
                    "color": 0x5B7CFA,
                    "footer": {"text": "ᴘʀɪᴍᴇ ɢᴇɴᴇʀᴀᴛɪᴏɴ ᴀssɪsᴛᴀɴᴛ • Role Panel"},
                }
            ],
        },
        allow_missing=True,
    )
    await request.app.state.db.execute(
        "DELETE FROM reaction_roles WHERE guild_id=? AND message_id=?", (guild_id, message_id)
    )
    return {"ok": True, "message_updated": message_updated}
