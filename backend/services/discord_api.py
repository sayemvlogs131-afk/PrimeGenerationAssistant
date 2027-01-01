from __future__ import annotations

import asyncio
import hashlib
import logging
import time
from typing import Any, Awaitable, Callable

import httpx
from fastapi import HTTPException

DISCORD_API = "https://discord.com/api/v10"
OAUTH_AUTHORIZE = "https://discord.com/oauth2/authorize"
OAUTH_TOKEN = f"{DISCORD_API}/oauth2/token"

log = logging.getLogger("prime-control")

MAX_RETRY_WAIT = 60.0
MAX_RATE_LIMIT_RETRIES = 3
MAX_SERVER_RETRIES = 2
RETRYABLE_METHODS = {"GET", "HEAD", "PUT", "PATCH", "DELETE"}
CACHE_SOFT_LIMIT = 512
LOCK_SOFT_LIMIT = 512


def _header_float(headers: httpx.Headers, name: str) -> float | None:
    raw = headers.get(name)
    if raw is None:
        return None
    try:
        return max(0.0, float(raw))
    except (TypeError, ValueError):
        return None


class DiscordAPIError(HTTPException):
    def __init__(self, status_code: int, detail: str, payload: Any = None):
        super().__init__(status_code=status_code, detail=detail)
        self.payload = payload


class DiscordREST:
    def __init__(self, bot_token: str, client_id: str, client_secret: str, redirect_uri: str):
        self.bot_token = bot_token
        self.client_id = client_id
        self.client_secret = client_secret
        self.redirect_uri = redirect_uri
        self._client = httpx.AsyncClient(timeout=20.0)
        self._cache: dict[tuple[Any, ...], tuple[float, Any]] = {}
        self._locks: dict[Any, asyncio.Lock] = {}
        self._lock_used: dict[Any, float] = {}
        self._route_until: dict[str, float] = {}
        self._global_until = 0.0

    async def close(self) -> None:
        await self._client.aclose()

    def _bot_headers(self) -> dict[str, str]:
        return {"Authorization": f"Bot {self.bot_token}"}

    def _user_headers(self, access_token: str) -> dict[str, str]:
        return {"Authorization": f"Bearer {access_token}"}

    def _lock_for(self, key: Any) -> asyncio.Lock:
        lock = self._locks.get(key)
        if lock is None:
            lock = asyncio.Lock()
            self._locks[key] = lock
        now = time.monotonic()
        self._lock_used[key] = now
        if len(self._locks) > LOCK_SOFT_LIMIT:
            cutoff = now - 300.0
            for other in list(self._locks):
                if other == key:
                    continue
                candidate = self._locks[other]
                if not candidate.locked() and self._lock_used.get(other, 0.0) < cutoff:
                    self._locks.pop(other, None)
                    self._lock_used.pop(other, None)
        return lock

    def _prune_cache(self, now: float) -> None:
        for key in list(self._cache):
            if self._cache[key][0] <= now:
                self._cache.pop(key, None)
        if len(self._cache) > CACHE_SOFT_LIMIT:
            # Keep the entries that expire furthest in the future.
            ordered = sorted(self._cache.items(), key=lambda item: item[1][0], reverse=True)
            self._cache = dict(ordered[: CACHE_SOFT_LIMIT // 2])

    async def _cached(self, key: tuple[Any, ...], ttl: float, fetcher: Callable[[], Awaitable[Any]]) -> Any:
        """Return a cached read result, coalescing concurrent identical fetches."""
        now = time.monotonic()
        cached = self._cache.get(key)
        if cached and cached[0] > now:
            return cached[1]
        if len(self._cache) > CACHE_SOFT_LIMIT:
            self._prune_cache(now)
        async with self._lock_for(("cache", key)):
            cached = self._cache.get(key)
            if cached and cached[0] > time.monotonic():
                return cached[1]
            value = await fetcher()
            self._cache[key] = (time.monotonic() + ttl, value)
            return value

    def _invalidate(self, prefix: tuple[Any, ...]) -> None:
        for key in list(self._cache):
            if key[: len(prefix)] == prefix:
                self._cache.pop(key, None)

    @staticmethod
    def _route_key(method: str, url: str, headers: dict[str, str] | None) -> str:
        path = url.split("?", 1)[0]
        auth = (headers or {}).get("Authorization") or (headers or {}).get("authorization") or ""
        auth_tag = hashlib.sha256(auth.encode("utf-8")).hexdigest()[:12] if auth else "anon"
        return f"{method.upper()} {hashlib.sha256(path.encode('utf-8')).hexdigest()[:16]} {auth_tag}"

    async def _wait_for_rate_limit_window(self, route_key: str) -> None:
        now = time.monotonic()
        if len(self._route_until) > 512:
            self._route_until = {k: v for k, v in self._route_until.items() if v > now}
        while True:
            now = time.monotonic()
            wait = max(self._global_until - now, self._route_until.get(route_key, 0.0) - now)
            if wait <= 0:
                return
            if wait > MAX_RETRY_WAIT:
                raise DiscordAPIError(
                    status_code=429,
                    detail="Discord rate limit is active. Please try again later.",
                )
            await asyncio.sleep(wait)

    async def _request(self, method: str, url: str, *, headers: dict[str, str] | None = None, data: Any = None, json: Any = None, params: Any = None, auth: tuple[str, str] | None = None) -> Any:
        method = method.upper()
        route_key = self._route_key(method, url, headers)
        rate_attempts = 0
        server_attempts = 0
        while True:
            await self._wait_for_rate_limit_window(route_key)
            try:
                r = await self._client.request(method, url, headers=headers, data=data, json=json, params=params, auth=auth)
            except httpx.TimeoutException as exc:
                if method in RETRYABLE_METHODS and server_attempts < MAX_SERVER_RETRIES:
                    server_attempts += 1
                    delay = 0.5 * (2 ** (server_attempts - 1))
                    log.warning(
                        "Discord %s %s timed out; retrying in %.1fs (%d/%d)",
                        method, route_key, delay, server_attempts, MAX_SERVER_RETRIES,
                    )
                    await asyncio.sleep(delay)
                    continue
                log.warning("Discord %s %s timed out: %s", method, route_key, exc)
                raise DiscordAPIError(
                    status_code=504,
                    detail="Discord API timed out. Please try again.",
                ) from exc
            except httpx.RequestError as exc:
                if method in RETRYABLE_METHODS and server_attempts < MAX_SERVER_RETRIES:
                    server_attempts += 1
                    delay = 0.5 * (2 ** (server_attempts - 1))
                    log.warning(
                        "Discord %s %s connection error; retrying in %.1fs (%d/%d)",
                        method, route_key, delay, server_attempts, MAX_SERVER_RETRIES,
                    )
                    await asyncio.sleep(delay)
                    continue
                log.warning("Discord %s %s connection error: %s", method, route_key, exc)
                raise DiscordAPIError(
                    status_code=503,
                    detail="Discord API is unavailable. Please try again.",
                ) from exc
            now = time.monotonic()

            payload = None
            if r.status_code != 204 and r.text:
                try:
                    payload = r.json()
                except Exception:
                    payload = r.text

            if r.status_code == 429:
                retry_after: float | None = None
                if isinstance(payload, dict):
                    try:
                        retry_after = float(payload["retry_after"])
                    except (KeyError, TypeError, ValueError):
                        retry_after = None
                if retry_after is None:
                    retry_after = _header_float(r.headers, "retry-after")
                if retry_after is None:
                    retry_after = _header_float(r.headers, "x-ratelimit-reset-after")
                if retry_after is None:
                    retry_after = 1.0
                retry_after = max(0.0, retry_after)
                is_global = bool(isinstance(payload, dict) and payload.get("global")) or (
                    r.headers.get("x-ratelimit-global", "").lower() == "true"
                )
                until = now + retry_after + 0.1
                if is_global:
                    self._global_until = max(self._global_until, until)
                else:
                    self._route_until[route_key] = max(self._route_until.get(route_key, 0.0), until)
                if retry_after > MAX_RETRY_WAIT - 0.5 or rate_attempts >= MAX_RATE_LIMIT_RETRIES:
                    raise DiscordAPIError(
                        status_code=429,
                        detail="Discord rate limit reached. Please try again shortly.",
                        payload=payload,
                    )
                rate_attempts += 1
                log.warning(
                    "Discord rate limited %s request; retrying in %.2fs (%d/%d)",
                    method, retry_after, rate_attempts, MAX_RATE_LIMIT_RETRIES,
                )
                # Loop back through _wait_for_rate_limit_window, which honors the
                # full recorded window exactly once (no double sleep).
                continue

            remaining = r.headers.get("x-ratelimit-remaining")
            reset_after = _header_float(r.headers, "x-ratelimit-reset-after")
            if remaining == "0" and reset_after is not None:
                self._route_until[route_key] = max(
                    self._route_until.get(route_key, 0.0), now + reset_after + 0.05
                )

            if (
                r.status_code >= 500
                and method in RETRYABLE_METHODS
                and server_attempts < MAX_SERVER_RETRIES
            ):
                server_attempts += 1
                delay = 0.5 * (2 ** (server_attempts - 1))
                log.warning(
                    "Discord %s %s failed with HTTP %s; retrying in %.1fs (%d/%d)",
                    method, route_key, r.status_code, delay, server_attempts, MAX_SERVER_RETRIES,
                )
                await asyncio.sleep(delay)
                continue

            if r.status_code == 204:
                return None
            if r.status_code >= 400:
                msg = payload.get("message") if isinstance(payload, dict) else str(payload)
                # Surface safe Discord error info.
                raise DiscordAPIError(status_code=r.status_code, detail=f"Discord API error: {msg}", payload=payload)
            return payload

    # OAuth2
    def authorize_url(self, state: str) -> str:
        from urllib.parse import urlencode
        params = {
            "client_id": self.client_id,
            "redirect_uri": self.redirect_uri,
            "response_type": "code",
            "scope": "identify guilds",
            "state": state,
            "prompt": "consent",
        }
        return f"{OAUTH_AUTHORIZE}?{urlencode(params)}"

    async def exchange_code(self, code: str) -> dict[str, Any]:
        if not self.client_id or not self.client_secret:
            raise DiscordAPIError(
                status_code=500,
                detail="Discord OAuth is not configured on the backend",
            )
        data = {
            "client_id": self.client_id,
            "client_secret": self.client_secret,
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": self.redirect_uri,
        }
        return await self._request("POST", OAUTH_TOKEN, data=data, headers={"Content-Type": "application/x-www-form-urlencoded"})

    async def get_user(self, access_token: str) -> dict[str, Any]:
        return await self._request("GET", f"{DISCORD_API}/users/@me", headers=self._user_headers(access_token))

    async def get_user_guilds(self, access_token: str) -> list[dict[str, Any]]:
        # Discord rate-limits /users/@me/guilds aggressively, and the dashboard
        # calls this from several endpoints at once. Cache per token briefly and
        # coalesce concurrent calls.
        token_tag = hashlib.sha256(access_token.encode("utf-8")).hexdigest()
        return await self._cached(
            ("user_guilds", token_tag),
            30.0,
            lambda: self._request("GET", f"{DISCORD_API}/users/@me/guilds", headers=self._user_headers(access_token)),
        )

    # Bot
    async def get_bot_guilds(self) -> list[dict[str, Any]]:
        async def fetch() -> list[dict[str, Any]]:
            # Bot guild list (may be paginated; enough for small usage)
            guilds: list[dict[str, Any]] = []
            after = None
            while True:
                params = {"limit": 200}
                if after:
                    params["after"] = after
                batch = await self._request("GET", f"{DISCORD_API}/users/@me/guilds", headers=self._bot_headers(), params=params)
                if not batch:
                    break
                guilds.extend(batch)
                if len(batch) < 200:
                    break
                after = batch[-1]["id"]
            return guilds

        return await self._cached(("bot_guilds",), 300.0, fetch)

    async def get_guild(self, guild_id: int) -> dict[str, Any]:
        return await self._cached(
            ("guild", int(guild_id)),
            60.0,
            lambda: self._request("GET", f"{DISCORD_API}/guilds/{guild_id}?with_counts=true", headers=self._bot_headers()),
        )

    async def get_guild_channels(self, guild_id: int) -> list[dict[str, Any]]:
        return await self._cached(
            ("channels", int(guild_id)),
            60.0,
            lambda: self._request("GET", f"{DISCORD_API}/guilds/{guild_id}/channels", headers=self._bot_headers()),
        )

    async def get_guild_roles(self, guild_id: int) -> list[dict[str, Any]]:
        return await self._cached(
            ("roles", int(guild_id)),
            60.0,
            lambda: self._request("GET", f"{DISCORD_API}/guilds/{guild_id}/roles", headers=self._bot_headers()),
        )

    async def get_members(self, guild_id: int, limit: int = 100, after: str | None = None) -> list[dict[str, Any]]:
        params: dict[str, Any] = {"limit": max(1, min(1000, limit))}
        if after:
            params["after"] = after
        return await self._request("GET", f"{DISCORD_API}/guilds/{guild_id}/members", headers=self._bot_headers(), params=params)

    async def get_all_members(self, guild_id: int, ttl: float = 30.0) -> list[dict[str, Any]]:
        """Fetch the full guild member list (paginated via ``after``), cached briefly."""

        async def fetch() -> list[dict[str, Any]]:
            members: list[dict[str, Any]] = []
            seen: set[str] = set()
            after: str | None = None
            while len(members) < 10000:
                params: dict[str, Any] = {"limit": 1000}
                if after:
                    params["after"] = after
                batch = await self._request(
                    "GET",
                    f"{DISCORD_API}/guilds/{guild_id}/members",
                    headers=self._bot_headers(),
                    params=params,
                )
                if not isinstance(batch, list) or not batch:
                    break
                added = 0
                for member in batch:
                    if not isinstance(member, dict):
                        continue
                    uid = str((member.get("user") or {}).get("id") or "")
                    if uid and uid in seen:
                        continue
                    if uid:
                        seen.add(uid)
                    members.append(member)
                    added += 1
                if len(batch) < 1000 or added == 0:
                    break
                after = str((batch[-1].get("user") or {}).get("id") or "")
                if not after:
                    break
            return members

        return await self._cached(("members_all", int(guild_id)), ttl, fetch)

    async def get_member(self, guild_id: int, user_id: int) -> dict[str, Any]:
        return await self._request("GET", f"{DISCORD_API}/guilds/{guild_id}/members/{user_id}", headers=self._bot_headers())

    async def patch_member(self, guild_id: int, user_id: int, payload: dict[str, Any], reason: str | None = None) -> Any:
        headers = self._bot_headers()
        if reason:
            headers["X-Audit-Log-Reason"] = reason[:512]
        try:
            return await self._request("PATCH", f"{DISCORD_API}/guilds/{guild_id}/members/{user_id}", headers=headers, json=payload)
        finally:
            self._invalidate(("members_all", int(guild_id)))

    async def add_role(self, guild_id: int, user_id: int, role_id: int, reason: str | None = None) -> Any:
        headers = self._bot_headers()
        if reason:
            headers["X-Audit-Log-Reason"] = reason[:512]
        try:
            return await self._request("PUT", f"{DISCORD_API}/guilds/{guild_id}/members/{user_id}/roles/{role_id}", headers=headers)
        finally:
            self._invalidate(("members_all", int(guild_id)))

    async def remove_role(self, guild_id: int, user_id: int, role_id: int, reason: str | None = None) -> Any:
        headers = self._bot_headers()
        if reason:
            headers["X-Audit-Log-Reason"] = reason[:512]
        try:
            return await self._request("DELETE", f"{DISCORD_API}/guilds/{guild_id}/members/{user_id}/roles/{role_id}", headers=headers)
        finally:
            self._invalidate(("members_all", int(guild_id)))

    async def ban_member(self, guild_id: int, user_id: int, reason: str | None = None, delete_seconds: int = 0) -> Any:
        headers = self._bot_headers()
        if reason:
            headers["X-Audit-Log-Reason"] = reason[:512]
        try:
            return await self._request("PUT", f"{DISCORD_API}/guilds/{guild_id}/bans/{user_id}", headers=headers, json={"delete_message_seconds": max(0, min(604800, delete_seconds))})
        finally:
            self._invalidate(("members_all", int(guild_id)))

    async def unban_member(self, guild_id: int, user_id: int, reason: str | None = None) -> Any:
        headers = self._bot_headers()
        if reason:
            headers["X-Audit-Log-Reason"] = reason[:512]
        return await self._request("DELETE", f"{DISCORD_API}/guilds/{guild_id}/bans/{user_id}", headers=headers)

    async def get_bans(self, guild_id: int, limit: int = 100) -> list[dict[str, Any]]:
        return await self._request("GET", f"{DISCORD_API}/guilds/{guild_id}/bans", headers=self._bot_headers(), params={"limit": max(1, min(1000, limit))})

    async def kick_member(self, guild_id: int, user_id: int, reason: str | None = None) -> Any:
        headers = self._bot_headers()
        if reason:
            headers["X-Audit-Log-Reason"] = reason[:512]
        try:
            return await self._request("DELETE", f"{DISCORD_API}/guilds/{guild_id}/members/{user_id}", headers=headers)
        finally:
            self._invalidate(("members_all", int(guild_id)))

    async def create_role(self, guild_id: int, payload: dict[str, Any], reason: str | None = None) -> dict[str, Any]:
        headers = self._bot_headers()
        if reason:
            headers["X-Audit-Log-Reason"] = reason[:512]
        try:
            return await self._request("POST", f"{DISCORD_API}/guilds/{guild_id}/roles", headers=headers, json=payload)
        finally:
            self._invalidate(("roles", int(guild_id)))

    async def patch_role(self, guild_id: int, role_id: int, payload: dict[str, Any], reason: str | None = None) -> dict[str, Any]:
        headers = self._bot_headers()
        if reason:
            headers["X-Audit-Log-Reason"] = reason[:512]
        try:
            return await self._request("PATCH", f"{DISCORD_API}/guilds/{guild_id}/roles/{role_id}", headers=headers, json=payload)
        finally:
            self._invalidate(("roles", int(guild_id)))

    async def delete_role(self, guild_id: int, role_id: int, reason: str | None = None) -> Any:
        headers = self._bot_headers()
        if reason:
            headers["X-Audit-Log-Reason"] = reason[:512]
        try:
            return await self._request("DELETE", f"{DISCORD_API}/guilds/{guild_id}/roles/{role_id}", headers=headers)
        finally:
            self._invalidate(("roles", int(guild_id)))
            self._invalidate(("members_all", int(guild_id)))

    async def send_message(self, channel_id: int, payload: dict[str, Any]) -> dict[str, Any]:
        return await self._request("POST", f"{DISCORD_API}/channels/{channel_id}/messages", headers=self._bot_headers(), json=payload)

    async def get_channel_webhooks(self, channel_id: int) -> list[dict[str, Any]]:
        return await self._request(
            "GET",
            f"{DISCORD_API}/channels/{channel_id}/webhooks",
            headers=self._bot_headers(),
        )

    async def create_channel_webhook(self, channel_id: int, name: str) -> dict[str, Any]:
        return await self._request(
            "POST",
            f"{DISCORD_API}/channels/{channel_id}/webhooks",
            headers=self._bot_headers(),
            json={"name": name},
        )

    async def delete_webhook(self, webhook_id: str | int) -> Any:
        return await self._request(
            "DELETE",
            f"{DISCORD_API}/webhooks/{webhook_id}",
            headers=self._bot_headers(),
        )

    async def execute_webhook(
        self,
        webhook_id: str | int,
        token: str,
        payload: dict[str, Any],
        *,
        wait: bool = True,
        thread_id: str | int | None = None,
    ) -> Any:
        params: dict[str, Any] = {}
        if wait:
            params["wait"] = "true"
        if thread_id:
            params["thread_id"] = str(thread_id)
        return await self._request(
            "POST",
            f"{DISCORD_API}/webhooks/{webhook_id}/{token}",
            json=payload,
            params=params or None,
        )

    async def get_message(self, channel_id: int, message_id: int) -> dict[str, Any]:
        return await self._request("GET", f"{DISCORD_API}/channels/{channel_id}/messages/{message_id}", headers=self._bot_headers())

    async def edit_message(self, channel_id: int, message_id: int, payload: dict[str, Any]) -> dict[str, Any]:
        return await self._request("PATCH", f"{DISCORD_API}/channels/{channel_id}/messages/{message_id}", headers=self._bot_headers(), json=payload)

    async def delete_message(self, channel_id: int, message_id: int, reason: str | None = None) -> Any:
        headers = self._bot_headers()
        if reason:
            headers["X-Audit-Log-Reason"] = reason[:512]
        return await self._request("DELETE", f"{DISCORD_API}/channels/{channel_id}/messages/{message_id}", headers=headers)

    async def get_messages(self, channel_id: int, limit: int = 100, before: str | None = None) -> list[dict[str, Any]]:
        params: dict[str, Any] = {"limit": max(1, min(100, limit))}
        if before:
            params["before"] = before
        return await self._request(
            "GET",
            f"{DISCORD_API}/channels/{channel_id}/messages",
            headers=self._bot_headers(),
            params=params,
        )

    async def get_channel(self, channel_id: int) -> dict[str, Any]:
        return await self._request("GET", f"{DISCORD_API}/channels/{channel_id}", headers=self._bot_headers())

    async def create_dm(self, recipient_id: int) -> dict[str, Any]:
        return await self._request(
            "POST",
            f"{DISCORD_API}/users/@me/channels",
            headers=self._bot_headers(),
            json={"recipient_id": str(recipient_id)},
        )

    async def add_reaction(self, channel_id: int, message_id: int, emoji: str) -> Any:
        from urllib.parse import quote
        return await self._request(
            "PUT",
            f"{DISCORD_API}/channels/{channel_id}/messages/{message_id}/reactions/{quote(emoji)}/@me",
            headers=self._bot_headers(),
        )

    async def get_reaction_users(
        self,
        channel_id: int,
        message_id: int,
        emoji: str,
        after: str | None = None,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        from urllib.parse import quote
        params: dict[str, Any] = {"limit": max(1, min(100, limit))}
        if after:
            params["after"] = str(after)
        return await self._request(
            "GET",
            f"{DISCORD_API}/channels/{channel_id}/messages/{message_id}/reactions/{quote(emoji)}",
            headers=self._bot_headers(),
            params=params,
        )

    async def patch_guild(self, guild_id: int, payload: dict[str, Any], reason: str | None = None) -> dict[str, Any]:
        headers = self._bot_headers()
        if reason:
            headers["X-Audit-Log-Reason"] = reason[:512]
        try:
            return await self._request("PATCH", f"{DISCORD_API}/guilds/{guild_id}", headers=headers, json=payload)
        finally:
            self._invalidate(("guild", int(guild_id)))
            self._invalidate(("bot_guilds",))

    async def patch_channel(self, channel_id: int, payload: dict[str, Any], reason: str | None = None) -> dict[str, Any]:
        headers = self._bot_headers()
        if reason:
            headers["X-Audit-Log-Reason"] = reason[:512]
        try:
            return await self._request("PATCH", f"{DISCORD_API}/channels/{channel_id}", headers=headers, json=payload)
        finally:
            self._invalidate(("channels",))

    async def get_me(self) -> dict[str, Any]:
        return await self._request("GET", f"{DISCORD_API}/users/@me", headers=self._bot_headers())

    async def get_app(self) -> dict[str, Any]:
        return await self._request("GET", f"{DISCORD_API}/oauth2/applications/@me", headers=self._bot_headers())

    async def get_global_commands(self, application_id: int) -> list[dict[str, Any]]:
        return await self._request(
            "GET",
            f"{DISCORD_API}/applications/{application_id}/commands",
            headers=self._bot_headers(),
        )
