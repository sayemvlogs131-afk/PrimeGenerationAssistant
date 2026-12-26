from __future__ import annotations

import time
from typing import Any

import httpx
from fastapi import HTTPException

DISCORD_API = "https://discord.com/api/v10"
OAUTH_AUTHORIZE = "https://discord.com/oauth2/authorize"
OAUTH_TOKEN = f"{DISCORD_API}/oauth2/token"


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

    async def close(self) -> None:
        await self._client.aclose()

    def _bot_headers(self) -> dict[str, str]:
        return {"Authorization": f"Bot {self.bot_token}"}

    def _user_headers(self, access_token: str) -> dict[str, str]:
        return {"Authorization": f"Bearer {access_token}"}

    async def _request(self, method: str, url: str, *, headers: dict[str, str] | None = None, data: Any = None, json: Any = None, params: Any = None, auth: tuple[str, str] | None = None) -> Any:
        r = await self._client.request(method, url, headers=headers, data=data, json=json, params=params, auth=auth)
        if r.status_code == 204:
            return None
        text = r.text
        payload = None
        if text:
            try:
                payload = r.json()
            except Exception:
                payload = text
        if r.status_code >= 400:
            msg = payload.get("message") if isinstance(payload, dict) else str(payload)
            # Surface safe Discord error info.
            raise DiscordAPIError(status_code=r.status_code, detail=f"Discord API error: {msg}")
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
        return await self._request("GET", f"{DISCORD_API}/users/@me/guilds", headers=self._user_headers(access_token))

    # Bot
    async def get_bot_guilds(self) -> list[dict[str, Any]]:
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

    async def get_guild(self, guild_id: int) -> dict[str, Any]:
        return await self._request("GET", f"{DISCORD_API}/guilds/{guild_id}?with_counts=true", headers=self._bot_headers())

    async def get_guild_channels(self, guild_id: int) -> list[dict[str, Any]]:
        return await self._request("GET", f"{DISCORD_API}/guilds/{guild_id}/channels", headers=self._bot_headers())

    async def get_guild_roles(self, guild_id: int) -> list[dict[str, Any]]:
        return await self._request("GET", f"{DISCORD_API}/guilds/{guild_id}/roles", headers=self._bot_headers())

    async def get_members(self, guild_id: int, limit: int = 100, after: str | None = None) -> list[dict[str, Any]]:
        params: dict[str, Any] = {"limit": max(1, min(1000, limit))}
        if after:
            params["after"] = after
        return await self._request("GET", f"{DISCORD_API}/guilds/{guild_id}/members", headers=self._bot_headers(), params=params)

    async def get_member(self, guild_id: int, user_id: int) -> dict[str, Any]:
        return await self._request("GET", f"{DISCORD_API}/guilds/{guild_id}/members/{user_id}", headers=self._bot_headers())

    async def patch_member(self, guild_id: int, user_id: int, payload: dict[str, Any], reason: str | None = None) -> Any:
        headers = self._bot_headers()
        if reason:
            headers["X-Audit-Log-Reason"] = reason[:512]
        return await self._request("PATCH", f"{DISCORD_API}/guilds/{guild_id}/members/{user_id}", headers=headers, json=payload)

    async def add_role(self, guild_id: int, user_id: int, role_id: int, reason: str | None = None) -> Any:
        headers = self._bot_headers()
        if reason:
            headers["X-Audit-Log-Reason"] = reason[:512]
        return await self._request("PUT", f"{DISCORD_API}/guilds/{guild_id}/members/{user_id}/roles/{role_id}", headers=headers)

    async def remove_role(self, guild_id: int, user_id: int, role_id: int, reason: str | None = None) -> Any:
        headers = self._bot_headers()
        if reason:
            headers["X-Audit-Log-Reason"] = reason[:512]
        return await self._request("DELETE", f"{DISCORD_API}/guilds/{guild_id}/members/{user_id}/roles/{role_id}", headers=headers)

    async def ban_member(self, guild_id: int, user_id: int, reason: str | None = None, delete_seconds: int = 0) -> Any:
        headers = self._bot_headers()
        if reason:
            headers["X-Audit-Log-Reason"] = reason[:512]
        return await self._request("PUT", f"{DISCORD_API}/guilds/{guild_id}/bans/{user_id}", headers=headers, json={"delete_message_seconds": max(0, min(604800, delete_seconds))})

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
        return await self._request("DELETE", f"{DISCORD_API}/guilds/{guild_id}/members/{user_id}", headers=headers)

    async def create_role(self, guild_id: int, payload: dict[str, Any], reason: str | None = None) -> dict[str, Any]:
        headers = self._bot_headers()
        if reason:
            headers["X-Audit-Log-Reason"] = reason[:512]
        return await self._request("POST", f"{DISCORD_API}/guilds/{guild_id}/roles", headers=headers, json=payload)

    async def patch_role(self, guild_id: int, role_id: int, payload: dict[str, Any], reason: str | None = None) -> dict[str, Any]:
        headers = self._bot_headers()
        if reason:
            headers["X-Audit-Log-Reason"] = reason[:512]
        return await self._request("PATCH", f"{DISCORD_API}/guilds/{guild_id}/roles/{role_id}", headers=headers, json=payload)

    async def delete_role(self, guild_id: int, role_id: int, reason: str | None = None) -> Any:
        headers = self._bot_headers()
        if reason:
            headers["X-Audit-Log-Reason"] = reason[:512]
        return await self._request("DELETE", f"{DISCORD_API}/guilds/{guild_id}/roles/{role_id}", headers=headers)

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
        return await self._request("PATCH", f"{DISCORD_API}/guilds/{guild_id}", headers=headers, json=payload)

    async def patch_channel(self, channel_id: int, payload: dict[str, Any], reason: str | None = None) -> dict[str, Any]:
        headers = self._bot_headers()
        if reason:
            headers["X-Audit-Log-Reason"] = reason[:512]
        return await self._request("PATCH", f"{DISCORD_API}/channels/{channel_id}", headers=headers, json=payload)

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
