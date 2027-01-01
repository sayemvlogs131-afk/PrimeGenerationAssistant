from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request

from backend.security.deps import require_csrf
from backend.security.guild import get_authorized_guild
from backend.utils.rest_helpers import assert_role_manageable, parse_bool, role_color_hex

router = APIRouter(prefix="/roles", tags=["roles"])

_HEX_DIGITS = set("0123456789abcdefABCDEF")


def _parse_color(value: Any, field: str = "color") -> int:
    raw = str(value if value is not None else "").strip().lstrip("#")
    if not raw or len(raw) > 6 or any(ch not in _HEX_DIGITS for ch in raw):
        raise HTTPException(status_code=400, detail=f"Invalid {field}")
    if len(raw) <= 6:
        parsed = int(raw, 16)
    else:
        raise HTTPException(status_code=400, detail=f"Invalid {field}")
    if not 0 <= parsed <= 0xFFFFFF:
        raise HTTPException(status_code=400, detail=f"Invalid {field}")
    return parsed


def _role(r: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": str(r.get("id")),
        "name": r.get("name"),
        "color": role_color_hex(r.get("color", 0)),
        "position": r.get("position", 0),
        "hoist": bool(r.get("hoist", False)),
        "mentionable": bool(r.get("mentionable", False)),
        "managed": bool(r.get("managed", False)),
        "permissions": str(r.get("permissions", "0")),
    }


@router.get("/{guild_id}")
async def list_roles(guild_id: int, request: Request, guild=Depends(get_authorized_guild)):
    roles = [_role(r) for r in await request.app.state.discord.get_guild_roles(guild_id)]
    roles.sort(key=lambda x: x["position"], reverse=True)
    return {"roles": roles}


@router.post("/{guild_id}")
async def create_role(guild_id: int, payload: dict[str, Any], request: Request, guild=Depends(get_authorized_guild), _=Depends(require_csrf)):
    name = str(payload.get("name") or "new-role").strip()[:100] or "new-role"
    raw_color = payload.get("color")
    color_int = _parse_color("#99aab5" if raw_color in (None, "") else raw_color)
    body: dict[str, Any] = {"name": name, "color": color_int}
    if "hoist" in payload:
        body["hoist"] = parse_bool(payload["hoist"], "hoist")
    if "mentionable" in payload:
        body["mentionable"] = parse_bool(payload["mentionable"], "mentionable")
    role = await request.app.state.discord.create_role(guild_id, body, reason="PRIME CONTROL: create role")
    return {"ok": True, "role": _role(role)}


@router.patch("/{guild_id}/{role_id}")
async def edit_role(guild_id: int, role_id: int, payload: dict[str, Any], request: Request, guild=Depends(get_authorized_guild), _=Depends(require_csrf)):
    await assert_role_manageable(request, guild_id, role_id)
    body: dict[str, Any] = {}
    if "name" in payload:
        name = str(payload["name"]).strip()[:100]
        if not name:
            raise HTTPException(status_code=400, detail="Role name cannot be empty")
        body["name"] = name
    if "hoist" in payload:
        body["hoist"] = parse_bool(payload["hoist"], "hoist")
    if "mentionable" in payload:
        body["mentionable"] = parse_bool(payload["mentionable"], "mentionable")
    if "color" in payload:
        body["color"] = _parse_color(payload["color"])
    if not body:
        raise HTTPException(status_code=400, detail="No role fields to update")
    role = await request.app.state.discord.patch_role(guild_id, role_id, body, reason="PRIME CONTROL: edit role")
    return {"ok": True, "role": _role(role)}


@router.delete("/{guild_id}/{role_id}")
async def delete_role(guild_id: int, role_id: int, request: Request, guild=Depends(get_authorized_guild), _=Depends(require_csrf)):
    await assert_role_manageable(request, guild_id, role_id)
    await request.app.state.discord.delete_role(guild_id, role_id, reason="PRIME CONTROL: delete role")
    return {"ok": True}
