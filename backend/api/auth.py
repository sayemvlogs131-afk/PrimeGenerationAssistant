from __future__ import annotations

import time
from urllib.parse import urlencode

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse, RedirectResponse

from backend.config import web_settings
from backend.security.deps import get_session, require_owner
from backend.security.sessions import SESSION_TTL_SECONDS
from backend.security.utils import client_ip, new_state

router = APIRouter(prefix="/auth", tags=["auth"])


def _set_cookie(resp, key: str, value: str, *, http_only: bool) -> None:
    resp.set_cookie(
        key,
        value,
        max_age=SESSION_TTL_SECONDS if key in {"pc_session", "pc_csrf"} else 600,
        httponly=http_only,
        secure=web_settings.cookie_secure,
        samesite=web_settings.cookie_samesite,
        path="/",
    )


def _clear_cookie(resp, key: str) -> None:
    resp.delete_cookie(
        key,
        path="/",
        secure=web_settings.cookie_secure,
        httponly=key != "pc_csrf",
        samesite=web_settings.cookie_samesite,
    )


@router.get("/login")
async def login(request: Request):
    request.app.state.login_limiter.check(client_ip(request))
    if not web_settings.discord_client_secret or web_settings.discord_client_secret == "PUT_YOUR_DISCORD_CLIENT_SECRET_HERE":
        raise HTTPException(status_code=500, detail="DISCORD_CLIENT_SECRET is not configured on the backend")
    state = new_state()
    request.app.state.oauth_states[state] = time.time()
    url = request.app.state.discord.authorize_url(state)
    # store state in signed temporary cookie too for extra binding
    resp = RedirectResponse(url, status_code=302)
    _set_cookie(resp, "pc_oauth_state", state, http_only=True)
    return resp


@router.get("/callback")
async def callback(request: Request, code: str | None = None, state: str | None = None, error: str | None = None):
    request.app.state.login_limiter.check(client_ip(request))
    if error:
        raise HTTPException(status_code=400, detail=f"Discord OAuth error: {error}")
    if not code or not state:
        raise HTTPException(status_code=400, detail="Missing OAuth code/state")
    cookie_state = request.cookies.get("pc_oauth_state")
    ts = request.app.state.oauth_states.pop(state, None)
    if not ts or cookie_state != state or time.time() - ts > 600:
        raise HTTPException(status_code=400, detail="Invalid or expired OAuth state")

    token = await request.app.state.discord.exchange_code(code)
    access_token = token.get("access_token")
    token_type = token.get("token_type", "Bearer")
    expires_in = int(token.get("expires_in") or 3600)
    if not access_token:
        raise HTTPException(status_code=400, detail="Discord did not return an access token")

    user = await request.app.state.discord.get_user(access_token)
    user_id = int(user["id"])
    if web_settings.owner_discord_id and user_id != web_settings.owner_discord_id:
        # do not create session
        target = f"{web_settings.frontend_url}/#/?denied=1"
        resp = RedirectResponse(target, status_code=302)
        _clear_cookie(resp, "pc_oauth_state")
        return resp

    is_owner = bool(web_settings.owner_discord_id) and user_id == web_settings.owner_discord_id
    signed, session = await request.app.state.sessions.create(
        user_id=user_id,
        username=f"{user.get('username','')}",
        avatar=user.get("avatar"),
        # Owner sessions are validated by OWNER_DISCORD_ID; do not persist the
        # OAuth token since it is not needed by the single-owner dashboard.
        access_token="" if is_owner else access_token,
        token_type=token_type,
        token_expires_in=expires_in,
    )
    resp = RedirectResponse(f"{web_settings.frontend_url}/#/servers", status_code=302)
    _clear_cookie(resp, "pc_oauth_state")
    _set_cookie(resp, "pc_session", signed, http_only=True)
    # CSRF token is also exposed to the frontend via /auth/me (works cross-origin
    # where the frontend cannot read backend-domain cookies from document.cookie).
    _set_cookie(resp, "pc_csrf", session.csrf_token, http_only=False)
    return resp


@router.get("/me")
async def me(request: Request):
    signed_cookie = request.cookies.get("pc_session")
    session = await request.app.state.sessions.get(signed_cookie)
    if not session:
        return JSONResponse({"authenticated": False}, status_code=200)
    if web_settings.owner_discord_id and session.user_id != web_settings.owner_discord_id:
        return JSONResponse({"authenticated": False, "denied": True}, status_code=200)
    avatar_url = None
    if session.avatar:
        avatar_url = f"https://cdn.discordapp.com/avatars/{session.user_id}/{session.avatar}.png?size=128"
    resp = JSONResponse({
        "authenticated": True,
        "owner": True,
        "user": {
            "id": str(session.user_id),
            "username": session.username,
            "avatar": avatar_url,
        },
        "csrfToken": session.csrf_token,
    })
    if signed_cookie:
        # Slide the persistent login cookie forward while the dashboard is used.
        _set_cookie(resp, "pc_session", request.app.state.sessions.refresh_cookie(session.session_id), http_only=True)
        _set_cookie(resp, "pc_csrf", session.csrf_token, http_only=False)
    return resp


@router.post("/logout")
async def logout(request: Request):
    session = await request.app.state.sessions.get(request.cookies.get("pc_session"))
    if session:
        await request.app.state.sessions.delete(session.session_id)
    resp = JSONResponse({"ok": True})
    _clear_cookie(resp, "pc_session")
    _clear_cookie(resp, "pc_csrf")
    _clear_cookie(resp, "pc_oauth_state")
    return resp
