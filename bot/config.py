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


def load_config() -> Config:
    guild_id_raw = os.environ.get("GUILD_ID")
    return Config(
        discord_token=os.environ["DISCORD_BOT_TOKEN"],
        timezone=os.environ.get("TZ", "UTC"),
        db_path=os.environ.get("DB_PATH", "data/discord-bday-bot.db"),
        announce_hour=int(os.environ.get("ANNOUNCE_HOUR", "9")),
        announce_minute=int(os.environ.get("ANNOUNCE_MINUTE", "0")),
        guild_id=int(guild_id_raw) if guild_id_raw is not None else None,
    )
