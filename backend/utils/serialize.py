from __future__ import annotations

from typing import Any

from fastapi import HTTPException


def ok(**data: Any) -> dict[str, Any]:
    return {"ok": True, **data}


def err(message: str, *, status_code: int = 400) -> HTTPException:
    return HTTPException(status_code=status_code, detail=message)


def serialize_user(u) -> dict[str, Any]:
    return {
        "id": str(u.id),
        "name": getattr(u, "name", None),
        "global_name": getattr(u, "global_name", None),
        "bot": bool(getattr(u, "bot", False)),
        "avatar": str(u.display_avatar.url) if getattr(u, "display_avatar", None) else None,
        "mention": f"<@{u.id}>",
    }


def serialize_member(m) -> dict[str, Any]:
    roles = []
    for r in getattr(m, "roles", []):
        if getattr(r, "name", "") == "@everyone":
            continue
        roles.append({"id": str(r.id), "name": r.name, "color": f"#{r.color.value:06x}", "position": r.position})
    roles.sort(key=lambda x: x["position"], reverse=True)
    return {
        **serialize_user(m),
        "nick": getattr(m, "nick", None),
        "display_name": getattr(m, "display_name", None),
        "joined_at": m.joined_at.isoformat() if getattr(m, "joined_at", None) else None,
        "created_at": m.created_at.isoformat() if getattr(m, "created_at", None) else None,
        "top_role": {"id": str(m.top_role.id), "name": m.top_role.name} if getattr(m, "top_role", None) and m.top_role.name != "@everyone" else None,
        "roles": roles,
        "is_owner": getattr(m, "guild", None) and m.id == m.guild.owner_id,
    }
