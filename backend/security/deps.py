from __future__ import annotations

import secrets

from fastapi import Depends, HTTPException, Request

from backend.config import web_settings
from backend.security.sessions import Session


async def get_session(request: Request) -> Session:
    session = await request.app.state.sessions.get(request.cookies.get("pc_session"))
    if not session:
        raise HTTPException(status_code=401, detail="Not authenticated")
    return session


def require_owner(session: Session = Depends(get_session)) -> Session:
    owner_id = web_settings.owner_discord_id
    if not owner_id:
        # Fail closed: never treat an unset owner configuration as "allow all".
        raise HTTPException(status_code=403, detail="Owner account is not configured")
    if session.user_id != owner_id:
        raise HTTPException(status_code=403, detail="ACCESS DENIED")
    return session


def require_csrf(request: Request, session: Session = Depends(require_owner)) -> Session:
    # CSRF: double-submit token (signed session + header).
    header = request.headers.get("x-csrf-token", "")
    if not header or not secrets.compare_digest(header, session.csrf_token):
        raise HTTPException(status_code=403, detail="Invalid CSRF token")
    return session
