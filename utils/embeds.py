from __future__ import annotations

from datetime import UTC, datetime

import discord

from config import BRAND_NAME, SERVER_NAME, settings


def utcnow() -> datetime:
    return datetime.now(UTC)


def dt_str(dt: datetime | None) -> str:
    if dt is None:
        return "Unknown"
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return discord.utils.format_dt(dt, style="F") + f" ({discord.utils.format_dt(dt, style='R')})"


BRAND_FOOTER = f"{SERVER_NAME} • {BRAND_NAME}"


def _hero_text(description: str) -> str:
    """Make the first line the big message; leave remaining details smaller.

    Discord renders markdown headings larger than normal embed text, so the
    main message gets a heading and supporting lines stay at normal size.
    Embed fields and the footer are already smaller again.
    """
    text = description.strip()
    if not text or text.startswith("#"):
        return description
    first, separator, rest = text.partition("\n")
    first = first.strip()
    if not first:
        return description
    prefix = "# " if len(first) <= 90 else "## "
    display = first if "**" in first else f"**{first}**"
    body = rest.strip("\n") if separator else ""
    return f"{prefix}{display}" + (f"\n\n{body}" if body else "")


def base_embed(
    title: str,
    description: str = "",
    *,
    color: int | None = None,
    icon: str | None = None,
    thumbnail: str | None = None,
    image: str | None = None,
    author_name: str | None = None,
    author_icon: str | None = None,
    hero: bool = True,
) -> discord.Embed:
    rendered = _hero_text(description) if hero and description else description
    if rendered and len(rendered) > 4096:
        rendered = rendered[:4093] + "..."
    if title and len(title) > 256:
        title = title[:253] + "..."
    embed = discord.Embed(
        title=title,
        description=rendered or None,
        color=color if color is not None else settings.default_color,
        timestamp=utcnow(),
    )
    embed.set_author(name=author_name or BRAND_NAME, icon_url=author_icon or icon)
    embed.set_footer(text=BRAND_FOOTER, icon_url=icon)
    if thumbnail:
        embed.set_thumbnail(url=thumbnail)
    if image:
        embed.set_image(url=image)
    return embed


def success_embed(title: str, description: str = "", *, hero: bool = True) -> discord.Embed:
    return base_embed(f"✅  {title}", description, color=0x2ECC71, hero=hero)


def error_embed(title: str, description: str = "", *, hero: bool = True) -> discord.Embed:
    return base_embed(f"❌  {title}", description, color=0xE74C3C, hero=hero)


def warning_embed(title: str, description: str = "", *, hero: bool = True) -> discord.Embed:
    return base_embed(f"⚠️  {title}", description, color=0xF39C12, hero=hero)


def info_embed(title: str, description: str = "", *, hero: bool = True) -> discord.Embed:
    return base_embed(f"✨  {title}", description, color=settings.default_color, hero=hero)


def modlog_embed(*, action: str, moderator: discord.abc.User, target: discord.abc.User | str, reason: str, case_id: int | None = None, extra: str | None = None) -> discord.Embed:
    embed = base_embed("🛡️  Moderation Log", f"**Action recorded for {SERVER_NAME}.**", color=0x5865F2)
    embed.add_field(name="📌 Action", value=f"`{action}`", inline=True)
    embed.add_field(name="👮 Moderator", value=f"{moderator.mention}\n`{moderator.id}`", inline=True)
    target_value = f"{target}" if isinstance(target, str) else f"{target.mention}\n`{target.id}`"
    embed.add_field(name="🎯 Target", value=target_value, inline=True)
    embed.add_field(name="📝 Reason", value=reason or "No reason provided.", inline=False)
    if case_id is not None:
        embed.add_field(name="🧾 Case ID", value=f"`#{case_id}`", inline=True)
    embed.add_field(name="🕒 Time", value=dt_str(utcnow()), inline=True)
    if extra:
        embed.add_field(name="📎 Details", value=extra, inline=False)
    return embed
