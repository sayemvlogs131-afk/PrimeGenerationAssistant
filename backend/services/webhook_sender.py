from __future__ import annotations

from typing import Any

from fastapi import HTTPException, Request

from backend.security.sessions import Session

WEBHOOK_NAME = "PRIME CONTROL Sender"
MAX_USERNAME_LENGTH = 80
THREAD_CHANNEL_TYPES = {10, 11, 12}


def _avatar_extension(avatar_hash: str) -> str:
    return "gif" if str(avatar_hash).startswith("a_") else "png"


def default_avatar_url(user_id: int) -> str:
    return f"https://cdn.discordapp.com/embed/avatars/{(int(user_id) >> 22) % 6}.png"


def guild_icon_url(guild_id: int | str, icon: str | None, size: int = 128) -> str | None:
    if not icon:
        return None
    return f"https://cdn.discordapp.com/icons/{guild_id}/{icon}.{_avatar_extension(icon)}?size={int(size)}"


def build_avatar_url(
    user_id: int,
    avatar_hash: str | None = None,
    *,
    guild_id: int | None = None,
    guild_avatar_hash: str | None = None,
) -> str:
    """Build a Discord CDN avatar URL for a user or guild member profile."""
    uid = int(user_id)
    if guild_id and guild_avatar_hash:
        return (
            f"https://cdn.discordapp.com/guilds/{int(guild_id)}/users/{uid}/avatars/"
            f"{guild_avatar_hash}.{_avatar_extension(str(guild_avatar_hash))}?size=256"
        )
    if avatar_hash:
        return (
            f"https://cdn.discordapp.com/avatars/{uid}/{avatar_hash}."
            f"{_avatar_extension(str(avatar_hash))}?size=256"
        )
    return default_avatar_url(uid)


def sanitize_webhook_username(value: Any, fallback: str = "Member") -> str:
    text = " ".join(str(value or "").split())
    if not text:
        text = " ".join(str(fallback or "").split()) or "Member"
    return text[:MAX_USERNAME_LENGTH]


async def resolve_member_identity(
    request: Request,
    guild_id: int,
    session: Session,
) -> tuple[str, str]:
    """Return the logged-in member's server display name and avatar URL."""
    member: dict[str, Any] | None = None
    try:
        member = await request.app.state.discord.get_member(guild_id, session.user_id)
    except HTTPException:
        member = None

    user = (member or {}).get("user") or {}
    display: Any = session.username
    if member:
        display = member.get("nick") or user.get("global_name") or user.get("username") or display
    username = sanitize_webhook_username(display, session.username)
    user_id = int(user.get("id") or session.user_id)
    avatar_url = build_avatar_url(
        user_id,
        user.get("avatar") or session.avatar,
        guild_id=guild_id if member else None,
        guild_avatar_hash=(member or {}).get("avatar"),
    )
    return username, avatar_url


def _permission_error(channel_label: str) -> HTTPException:
    return HTTPException(
        status_code=403,
        detail=(
            f"I need the Manage Webhooks and Send Messages permissions in {channel_label} "
            "to send messages as you. Grant them to my role, or send as the bot account instead."
        ),
    )


def _webhook_target(channel: dict[str, Any]) -> tuple[int, str | None]:
    """Return (channel to own the webhook, thread id to deliver into)."""
    channel_id = int(channel.get("id"))
    ctype = int(channel.get("type") or 0)
    if ctype in THREAD_CHANNEL_TYPES:
        parent_id = channel.get("parent_id")
        if not parent_id:
            raise HTTPException(status_code=400, detail="This thread has no parent channel for webhook delivery")
        return int(parent_id), str(channel_id)
    return channel_id, None


def _bot_identity_ids(request: Request) -> set[str]:
    ids: set[str] = set()
    bot_user = getattr(getattr(request.app.state, "runtime", None), "bot_user", None) or {}
    if bot_user.get("id"):
        ids.add(str(bot_user["id"]))
    client_id = getattr(getattr(request.app.state, "discord", None), "client_id", "") or ""
    if str(client_id).isdigit():
        ids.add(str(client_id))
    return ids


def _webhook_is_owned_by_bot(webhook: dict[str, Any], bot_ids: set[str]) -> bool:
    """Reject a same-named webhook that clearly belongs to another application."""
    if not bot_ids:
        return True
    app_id = webhook.get("application_id")
    if app_id and str(app_id) not in bot_ids:
        return False
    owner = webhook.get("user")
    if isinstance(owner, dict) and owner.get("id") and str(owner["id"]) not in bot_ids:
        return False
    return True


async def _find_or_create_webhook(
    request: Request,
    channel_id: int,
    channel_label: str,
) -> tuple[dict[str, Any], bool]:
    discord = request.app.state.discord
    try:
        webhooks = await discord.get_channel_webhooks(channel_id)
    except HTTPException as exc:
        if exc.status_code == 403:
            raise _permission_error(channel_label) from exc
        raise
    bot_ids = _bot_identity_ids(request)
    for webhook in webhooks or []:
        if not isinstance(webhook, dict):
            continue
        if (
            str(webhook.get("name") or "") == WEBHOOK_NAME
            and int(webhook.get("type") or 1) == 1
            and webhook.get("token")
            and _webhook_is_owned_by_bot(webhook, bot_ids)
        ):
            return webhook, False
    try:
        webhook = await discord.create_channel_webhook(channel_id, WEBHOOK_NAME)
    except HTTPException as exc:
        if exc.status_code == 403:
            raise _permission_error(channel_label) from exc
        raise
    if not webhook or not webhook.get("token") or not webhook.get("id"):
        raise HTTPException(status_code=502, detail="Discord did not return a usable webhook")
    return webhook, True


async def send_as_member(
    request: Request,
    *,
    guild_id: int,
    channel: dict[str, Any],
    channel_label: str,
    session: Session,
    payload: dict[str, Any],
) -> dict[str, Any]:
    """Send a message through a channel webhook using the member's display name/avatar."""
    discord = request.app.state.discord
    webhook_channel_id, thread_id = _webhook_target(channel)
    username, avatar_url = await resolve_member_identity(request, guild_id, session)
    webhook, created = await _find_or_create_webhook(request, webhook_channel_id, channel_label)
    body = dict(payload)
    body["username"] = username
    body["avatar_url"] = avatar_url

    async def _execute(active_webhook: dict[str, Any]) -> Any:
        try:
            return await discord.execute_webhook(
                active_webhook["id"],
                active_webhook["token"],
                body,
                wait=True,
                thread_id=thread_id,
            )
        except HTTPException as exc:
            if exc.status_code == 403:
                raise _permission_error(channel_label) from exc
            raise

    try:
        message = await _execute(webhook)
    except HTTPException as exc:
        if exc.status_code not in (401, 404) or created:
            raise
        # The saved webhook was removed or its token is no longer valid: recreate once.
        try:
            await discord.delete_webhook(webhook["id"])
        except HTTPException:
            pass
        try:
            webhook = await discord.create_channel_webhook(webhook_channel_id, WEBHOOK_NAME)
        except HTTPException as create_exc:
            if create_exc.status_code == 403:
                raise _permission_error(channel_label) from create_exc
            raise
        if not webhook or not webhook.get("token") or not webhook.get("id"):
            raise HTTPException(status_code=502, detail="Discord did not return a usable webhook") from exc
        message = await _execute(webhook)

    if not isinstance(message, dict) or not message.get("id"):
        raise HTTPException(status_code=502, detail="Discord did not confirm the webhook message")
    return {
        "message": message,
        "display_name": username,
        "avatar_url": avatar_url,
        "webhook_id": str(webhook.get("id")),
    }
