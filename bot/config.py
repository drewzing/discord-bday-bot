import os
from dataclasses import dataclass


@dataclass
class Config:
    discord_token: str
    timezone: str
    db_path: str
    announce_hour: int
    announce_minute: int
    guild_id: int | None = None


def _optional_env(name: str) -> str | None:
    value = os.environ.get(name, "").strip()
    return value or None


def load_config() -> Config:
    guild_id = _optional_env("GUILD_ID")
    return Config(
        discord_token=os.environ["DISCORD_BOT_TOKEN"],
        timezone=_optional_env("TZ") or "UTC",
        db_path=_optional_env("DB_PATH") or "data/discord-bday-bot.db",
        announce_hour=int(_optional_env("ANNOUNCE_HOUR") or "9"),
        announce_minute=int(_optional_env("ANNOUNCE_MINUTE") or "0"),
        guild_id=int(guild_id) if guild_id is not None else None,
    )
