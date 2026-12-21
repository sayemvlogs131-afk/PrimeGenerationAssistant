from __future__ import annotations

from discord import app_commands

# Common cooldown helpers
mod_cooldown = app_commands.checks.cooldown(2, 5.0)  # 2 per 5s per user
config_cooldown = app_commands.checks.cooldown(2, 10.0)
utility_cooldown = app_commands.checks.cooldown(3, 10.0)
heavy_cooldown = app_commands.checks.cooldown(1, 10.0)
