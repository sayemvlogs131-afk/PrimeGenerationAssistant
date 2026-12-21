from __future__ import annotations

from fastapi import APIRouter, Depends, Request

from backend.security.guild import get_authorized_guild

router = APIRouter(prefix="/meta", tags=["meta"])


@router.get("/{guild_id}/channels")
async def channels(guild_id: int, request: Request, guild=Depends(get_authorized_guild)):
    chans = await request.app.state.discord.get_guild_channels(guild_id)
    out = []
    for c in chans:
        out.append({
            "id": str(c.get("id")),
            "name": c.get("name"),
            "type": c.get("type"),  # numeric discord type
            "position": c.get("position", 0),
            "parent_id": str(c.get("parent_id")) if c.get("parent_id") else None,
        })
    out.sort(key=lambda x: (x.get("type", 0), x.get("position", 0)))
    return {"channels": out}


@router.get("/{guild_id}/roles")
async def roles(guild_id: int, request: Request, guild=Depends(get_authorized_guild)):
    roles = await request.app.state.discord.get_guild_roles(guild_id)
    out = []
    for r in roles:
        out.append({
            "id": str(r.get("id")),
            "name": r.get("name"),
            "position": r.get("position", 0),
            "managed": r.get("managed", False),
            "color": f"#{int(r.get('color',0)):06x}",
            "permissions": str(r.get("permissions", "0")),
        })
    out.sort(key=lambda x: x["position"], reverse=True)
    return {"roles": out}
