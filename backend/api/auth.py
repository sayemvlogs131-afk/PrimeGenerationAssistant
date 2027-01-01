from __future__ import annotations

import secrets

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse, RedirectResponse
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer

from backend.config import web_settings
from backend.security.sessions import SESSION_TTL_SECONDS
from backend.security.utils import client_ip, new_state
from backend.services.webhook_sender import build_avatar_url

router = APIRouter(prefix="/auth", tags=["auth"])

OAUTH_STATE_MAX_AGE = 600
OAUTH_PLACEHOLDER_SECRET = "PUT_YOUR_DISCORD_CLIENT_SECRET_HERE"


def _state_serializer() -> URLSafeTimedSerializer:
    return URLSafeTimedSerializer(web_settings.session_secret, salt="prime-control-oauth-state")


def _owner_id() -> int:
    owner_id = web_settings.owner_discord_id
    if not owner_id:
        raise HTTPException(status_code=503, detail="Owner account is not configured on the backend")
    return owner_id


def _require_oauth_config() -> None:
    if not web_settings.discord_client_id:
        raise HTTPException(status_code=500, detail="DISCORD_CLIENT_ID is not configured on the backend")
    if (
        not web_settings.discord_client_secret
        or web_settings.discord_client_secret == OAUTH_PLACEHOLDER_SECRET
    ):
        raise HTTPException(status_code=500, detail="DISCORD_CLIENT_SECRET is not configured on the backend")


def _set_cookie(resp, key: str, value: str, *, http_only: bool) -> None:
    resp.set_cookie(
        key,
        value,
        max_age=SESSION_TTL_SECONDS if key in {"pc_session", "pc_csrf"} else OAUTH_STATE_MAX_AGE,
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
    _owner_id()
    _require_oauth_config()
    state = new_state()
    url = request.app.state.discord.authorize_url(state)
    # Bind the state to this browser with a short-lived signed cookie. This
    # keeps OAuth working across backend restarts without a server-side store.
    signed_state = _state_serializer().dumps(state)
    resp = RedirectResponse(url, status_code=302)
    _set_cookie(resp, "pc_oauth_state", signed_state, http_only=True)
    return resp


@router.get("/callback")
async def callback(
    request: Request,
    code: str | None = None,
    state: str | None = None,
    error: str | None = None,
):
    request.app.state.login_limiter.check(client_ip(request))
    if error:
        raise HTTPException(status_code=400, detail=f"Discord OAuth error: {error}")
    if not code or not state:
        raise HTTPException(status_code=400, detail="Missing OAuth code/state")
    owner_id = _owner_id()

    # Validate the state cookie BEFORE consuming/using anything so a
    # mismatched request cannot burn a valid login attempt.
    cookie_state = request.cookies.get("pc_oauth_state")
    if not cookie_state:
        raise HTTPException(status_code=400, detail="Invalid or expired OAuth state")
    try:
        expected_state = str(_state_serializer().loads(cookie_state, max_age=OAUTH_STATE_MAX_AGE))
    except (BadSignature, SignatureExpired):
        raise HTTPException(status_code=400, detail="Invalid or expired OAuth state")
    if not secrets.compare_digest(expected_state, state):
        raise HTTPException(status_code=400, detail="Invalid or expired OAuth state")

    discord = request.app.state.discord
    try:
        token = await discord.exchange_code(code)
    except HTTPException as exc:
        if exc.status_code in (400, 401, 403):
            raise HTTPException(status_code=400, detail="Discord authorization failed. Please sign in again.") from exc
        raise
    if not isinstance(token, dict) or not token.get("access_token"):
        raise HTTPException(status_code=400, detail="Discord did not return an access token")
    access_token = str(token["access_token"])
    token_type = str(token.get("token_type") or "Bearer")
    try:
        expires_in = int(token.get("expires_in") or 3600)
    except (TypeError, ValueError):
        expires_in = 3600

    try:
        user = await discord.get_user(access_token)
    except HTTPException as exc:
        if exc.status_code in (400, 401, 403):
            raise HTTPException(status_code=400, detail="Discord authorization failed. Please sign in again.") from exc
        raise
    try:
        user_id = int(user["id"])
    except (KeyError, TypeError, ValueError):
        raise HTTPException(status_code=400, detail="Discord did not return a valid user")
    if user_id != owner_id:
        # Never create or persist a session for a non-owner account.
        target = f"{web_settings.frontend_url}/#/?denied=1"
        resp = RedirectResponse(target, status_code=302)
        _clear_cookie(resp, "pc_oauth_state")
        return resp

    signed, session = await request.app.state.sessions.create(
        user_id=user_id,
        username=f"{user.get('username', '')}",
        avatar=user.get("avatar"),
        # Owner sessions are validated by OWNER_DISCORD_ID; do not persist the
        # OAuth token since it is not needed by the single-owner dashboard.
        access_token="",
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
    owner_id = web_settings.owner_discord_id
    if not owner_id or session.user_id != owner_id:
        await request.app.state.sessions.delete(session.session_id)
        resp = JSONResponse({"authenticated": False, "denied": True}, status_code=200)
        _clear_cookie(resp, "pc_session")
        _clear_cookie(resp, "pc_csrf")
        return resp
    avatar_url = build_avatar_url(session.user_id, session.avatar) if session.avatar else None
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
        header = request.headers.get("x-csrf-token", "")
        if not header or not secrets.compare_digest(header, session.csrf_token):
            raise HTTPException(status_code=403, detail="Invalid CSRF token")
        await request.app.state.sessions.delete(session.session_id)
    resp = JSONResponse({"ok": True})
    _clear_cookie(resp, "pc_session")
    _clear_cookie(resp, "pc_csrf")
    _clear_cookie(resp, "pc_oauth_state")
    return resp
