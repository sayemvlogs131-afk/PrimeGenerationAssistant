from __future__ import annotations

import secrets
import time
from dataclasses import dataclass, field
from typing import Any

from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer

SESSION_TTL_SECONDS = 60 * 60 * 24 * 365  # 1 year, sliding while the dashboard is used
SESSION_TOUCH_INTERVAL_SECONDS = 60  # persist sliding activity at most once per minute

SESSION_SCHEMA = """
CREATE TABLE IF NOT EXISTS web_sessions (
    session_id TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL,
    username TEXT,
    avatar TEXT,
    access_token TEXT,
    token_type TEXT,
    expires_at REAL,
    csrf_token TEXT,
    created_at REAL NOT NULL,
    last_seen_at REAL NOT NULL
)
"""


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
    last_seen_at: float = field(default_factory=time.time)


def _session_from_row(row: Any) -> Session:
    created_at = float(row["created_at"] or 0)
    last_seen = row["last_seen_at"]
    return Session(
        session_id=str(row["session_id"]),
        user_id=int(row["user_id"]),
        username=str(row["username"] or ""),
        avatar=row["avatar"] or None,
        access_token=str(row["access_token"] or ""),
        token_type=str(row["token_type"] or "Bearer"),
        expires_at=float(row["expires_at"] or 0),
        csrf_token=str(row["csrf_token"] or ""),
        created_at=created_at,
        last_seen_at=float(last_seen) if last_seen is not None else created_at,
    )


class SessionStore:
    """Owner session store backed by the shared database.

    Sessions survive backend restarts, PC reboots and browser restarts. The
    signed cookie only holds a random session id; the session record lives in
    the ``web_sessions`` table and is removed on logout or after long
    inactivity. When no database is provided it falls back to memory only.
    """

    def __init__(self, secret: str, ttl_seconds: int = SESSION_TTL_SECONDS, db: Any = None):
        self._serializer = URLSafeTimedSerializer(secret, salt="prime-control-session")
        self._ttl = int(ttl_seconds)
        self._db = db
        self._sessions: dict[str, Session] = {}
        self._touched: dict[str, float] = {}

    @property
    def ttl_seconds(self) -> int:
        return self._ttl

    async def ensure_schema(self) -> None:
        if self._db is not None:
            await self._db.execute(SESSION_SCHEMA)

    def refresh_cookie(self, session_id: str) -> str:
        """Re-sign the session cookie to slide its expiry forward."""
        return self._serializer.dumps(session_id)

    async def create(
        self,
        *,
        user_id: int,
        username: str,
        avatar: str | None,
        access_token: str,
        token_type: str,
        token_expires_in: int,
    ) -> tuple[str, Session]:
        sid = secrets.token_urlsafe(32)
        now = time.time()
        session = Session(
            session_id=sid,
            user_id=user_id,
            username=username,
            avatar=avatar,
            access_token=access_token,
            token_type=token_type,
            expires_at=now + max(60, int(token_expires_in)),
            csrf_token=secrets.token_urlsafe(24),
            created_at=now,
            last_seen_at=now,
        )
        if self._db is not None:
            await self._db.execute(
                "INSERT INTO web_sessions "
                "(session_id, user_id, username, avatar, access_token, token_type, "
                "expires_at, csrf_token, created_at, last_seen_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    session.session_id,
                    session.user_id,
                    session.username,
                    session.avatar,
                    session.access_token,
                    session.token_type,
                    session.expires_at,
                    session.csrf_token,
                    session.created_at,
                    session.last_seen_at,
                ),
            )
        self._sessions[sid] = session
        self._touched[sid] = now
        return self._serializer.dumps(sid), session

    async def get(self, signed_cookie: str | None) -> Session | None:
        if not signed_cookie:
            return None
        try:
            sid = str(self._serializer.loads(signed_cookie, max_age=self._ttl))
        except (BadSignature, SignatureExpired):
            return None
        now = time.time()
        session: Session | None = None
        if self._db is not None:
            # Always verify against the database so a session revoked from
            # another worker/process (or expired by cleanup) cannot be
            # resurrected from the in-memory cache.
            row = await self._db.fetchone(
                "SELECT * FROM web_sessions WHERE session_id = ?", (sid,)
            )
            if row is None:
                self._sessions.pop(sid, None)
                self._touched.pop(sid, None)
                return None
            session = _session_from_row(row)
            self._sessions[sid] = session
        else:
            session = self._sessions.get(sid)
        if session is None:
            return None
        if now - session.last_seen_at > self._ttl:
            await self.delete(sid)
            return None
        # Slide activity on every use in memory, and persist the new
        # last_seen_at at most once per SESSION_TOUCH_INTERVAL_SECONDS.
        previous_seen = session.last_seen_at
        session.last_seen_at = now
        if self._db is not None:
            last_touch = self._touched.get(sid, previous_seen)
            if now - last_touch >= SESSION_TOUCH_INTERVAL_SECONDS:
                await self._db.execute(
                    "UPDATE web_sessions SET last_seen_at = ? WHERE session_id = ?",
                    (now, sid),
                )
                self._touched[sid] = now
            else:
                self._touched[sid] = last_touch
        return session

    async def delete(self, session_id: str) -> None:
        self._sessions.pop(session_id, None)
        self._touched.pop(session_id, None)
        if self._db is not None:
            await self._db.execute(
                "DELETE FROM web_sessions WHERE session_id = ?", (session_id,)
            )

    async def cleanup(self) -> None:
        now = time.time()
        cutoff = now - self._ttl
        expired = [
            sid for sid, s in self._sessions.items() if s.last_seen_at < cutoff
        ]
        for sid in expired:
            self._sessions.pop(sid, None)
            self._touched.pop(sid, None)
        if self._db is not None:
            await self._db.execute(
                "DELETE FROM web_sessions WHERE last_seen_at < ?", (cutoff,)
            )
