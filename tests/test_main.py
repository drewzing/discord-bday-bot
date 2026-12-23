from unittest.mock import AsyncMock, Mock

from bot.config import Config
from bot.main import build_bot


def _config():
    return Config(
        discord_token="abc123",
        timezone="UTC",
        db_path=":memory:",
        announce_hour=9,
        announce_minute=0,
    )


def test_build_bot_enables_guilds_intent():
    bot = build_bot(_config())

    assert bot.intents.guilds is True


def test_build_bot_enables_members_intent():
    bot = build_bot(_config())

    assert bot.intents.members is True


def test_build_bot_disables_message_content_intent():
    bot = build_bot(_config())

    assert bot.intents.message_content is False


def test_build_bot_stores_config_reference():
    config = _config()

    bot = build_bot(config)

    assert bot.config is config


async def test_setup_hook_gives_both_cogs_the_configured_timezone(monkeypatch):
    config = _config()
    config.timezone = "America/New_York"
    bot = build_bot(config)
    monkeypatch.setattr("bot.scheduler.start_loop", Mock())
    monkeypatch.setattr(bot.tree, "sync", AsyncMock())

    await bot.setup_hook()

    assert bot.get_cog("BirthdaysCog").timezone == "America/New_York"
    assert bot.get_cog("AdminCog").timezone == "America/New_York"
