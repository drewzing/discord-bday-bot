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
