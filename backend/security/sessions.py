from __future__ import annotations

import secrets
import time
from dataclasses import dataclass, field
from typing import Any

from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer


@dataclass
class Session:
    session_id: str
    user_id: int
    username: str
    avatar: str | None
    access_token: str
    token_type: str
    expires_at: float
    csrf_token: str
    created_at: float = field(default_factory=time.time)


class SessionStore:
    """Small in-memory session store.

    This dashboard is single-owner and low-traffic; in-memory sessions are fine
    for a single running backend process. Sessions expire and can be revoked.
    """

    def __init__(self, secret: str, ttl_seconds: int = 60 * 60 * 12):
        self._serializer = URLSafeTimedSerializer(secret, salt="prime-control-session")
        self._ttl = ttl_seconds
        self._sessions: dict[str, Session] = {}

    def create(self, *, user_id: int, username: str, avatar: str | None, access_token: str, token_type: str, token_expires_in: int) -> tuple[str, Session]:
        sid = secrets.token_urlsafe(32)
        session = Session(
            session_id=sid,
            user_id=user_id,
            username=username,
            avatar=avatar,
            access_token=access_token,
            token_type=token_type,
            expires_at=time.time() + max(60, int(token_expires_in)),
            csrf_token=secrets.token_urlsafe(24),
        )
        self._sessions[sid] = session
        return self._serializer.dumps(sid), session

    def get(self, signed_cookie: str | None) -> Session | None:
        if not signed_cookie:
            return None
        try:
            sid = self._serializer.loads(signed_cookie, max_age=self._ttl)
        except (BadSignature, SignatureExpired):
            return None
        session = self._sessions.get(str(sid))
        if not session:
            return None
        # Absolute TTL guard.
        if time.time() - session.created_at > self._ttl:
            self.delete(session.session_id)
            return None
        return session

    def delete(self, session_id: str) -> None:
        self._sessions.pop(session_id, None)

    def cleanup(self) -> None:
        now = time.time()
        expired = [sid for sid, s in self._sessions.items() if now - s.created_at > self._ttl]
        for sid in expired:
            self._sessions.pop(sid, None)
