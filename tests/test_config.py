import pytest
from bot.config import load_config


def test_load_config_reads_required_and_defaults(monkeypatch):
    monkeypatch.setenv("DISCORD_BOT_TOKEN", "abc123")
    monkeypatch.delenv("TZ", raising=False)
    monkeypatch.delenv("DB_PATH", raising=False)
    monkeypatch.delenv("ANNOUNCE_HOUR", raising=False)
    monkeypatch.delenv("ANNOUNCE_MINUTE", raising=False)
    monkeypatch.delenv("GUILD_ID", raising=False)

    config = load_config()

    assert config.discord_token == "abc123"
    assert config.timezone == "UTC"
    assert config.db_path == "data/discord-bday-bot.db"
    assert config.announce_hour == 9
    assert config.announce_minute == 0
    assert config.guild_id is None


def test_load_config_reads_guild_id_when_set(monkeypatch):
    monkeypatch.setenv("DISCORD_BOT_TOKEN", "abc123")
    monkeypatch.setenv("GUILD_ID", "123456789012345678")

    config = load_config()

    assert config.guild_id == 123456789012345678


def test_load_config_reads_overrides(monkeypatch):
    monkeypatch.setenv("DISCORD_BOT_TOKEN", "xyz789")
    monkeypatch.setenv("TZ", "America/New_York")
    monkeypatch.setenv("DB_PATH", "data/custom.db")
    monkeypatch.setenv("ANNOUNCE_HOUR", "14")
    monkeypatch.setenv("ANNOUNCE_MINUTE", "30")

    config = load_config()

    assert config.timezone == "America/New_York"
    assert config.db_path == "data/custom.db"
    assert config.announce_hour == 14
    assert config.announce_minute == 30


def test_load_config_missing_token_raises(monkeypatch):
    monkeypatch.delenv("DISCORD_BOT_TOKEN", raising=False)

    with pytest.raises(KeyError):
        load_config()
