from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import discord
import pytest

from bot import db
from bot.config import Config
from bot.main import build_bot, run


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


async def test_commands_are_registered_guild_only(monkeypatch):
    bot = build_bot(_config())
    monkeypatch.setattr("bot.scheduler.start_loop", Mock())
    monkeypatch.setattr(bot.tree, "sync", AsyncMock())

    await bot.setup_hook()

    contexts = {c.name: c.to_dict(bot.tree)["contexts"] for c in bot.tree.get_commands()}
    assert contexts == {"birthday": [0], "birthday-admin": [0]}  # 0 = GUILD


async def test_setup_hook_gives_the_admin_cog_the_configured_time(monkeypatch):
    config = _config()
    config.announce_hour, config.announce_minute = 7, 45
    bot = build_bot(config)
    monkeypatch.setattr("bot.scheduler.start_loop", Mock())
    monkeypatch.setattr(bot.tree, "sync", AsyncMock())

    await bot.setup_hook()

    cog = bot.get_cog("AdminCog")
    assert (cog.announce_hour, cog.announce_minute) == (7, 45)


async def test_command_and_option_descriptions_fit_discords_limit(monkeypatch):
    bot = build_bot(_config())
    monkeypatch.setattr("bot.scheduler.start_loop", Mock())
    monkeypatch.setattr(bot.tree, "sync", AsyncMock())

    await bot.setup_hook()

    descriptions = []
    for command in bot.tree.walk_commands():
        descriptions.append(command.description)
        descriptions += [p.description for p in getattr(command, "parameters", [])]
    assert len(descriptions) > 10
    assert all(len(text) <= 100 for text in descriptions)


async def test_import_descriptions_show_a_numeric_example(monkeypatch):
    bot = build_bot(_config())
    monkeypatch.setattr("bot.scheduler.start_loop", Mock())
    monkeypatch.setattr(bot.tree, "sync", AsyncMock())

    await bot.setup_hook()

    command = bot.get_cog("AdminCog").admin_import
    for text in (command.description, command.get_parameter("entries").description):
        assert "<@123456789012345678> 08/25" in text


SORRY = "Something went wrong and the command may not have finished. The bot's log has the details."


class FailingInteraction:
    """A /birthday me invocation as discord.py's command tree receives it."""

    type = discord.InteractionType.application_command
    data = {"name": "birthday", "type": 1, "options": [{"name": "me", "type": 1, "options": []}]}
    guild = guild_id = _state = None
    command_failed = False

    def __init__(self, responded: bool):
        self.user = SimpleNamespace(id=111)
        self.response = SimpleNamespace(is_done=lambda: responded, send_message=AsyncMock())
        self.followup = SimpleNamespace(send=AsyncMock())

    @property
    def command(self):
        return self._cs_command


async def run_failing_command(monkeypatch, interaction):
    """Dispatch through the real tree, with the database broken."""
    bot = build_bot(_config())
    monkeypatch.setattr("bot.scheduler.start_loop", Mock())
    monkeypatch.setattr(bot.tree, "sync", AsyncMock())
    await bot.setup_hook()
    monkeypatch.setattr(db, "get_connection", Mock(side_effect=OSError("disk gone")))

    await bot.tree._call(interaction)


@pytest.mark.parametrize("responded", [False, True], ids=["unanswered", "deferred"])
async def test_a_failing_command_is_logged_and_answered(monkeypatch, caplog, responded):
    interaction = FailingInteraction(responded)

    await run_failing_command(monkeypatch, interaction)

    used, unused = interaction.response.send_message, interaction.followup.send
    if responded:
        used, unused = unused, used
    used.assert_awaited_once_with(SORRY, ephemeral=True)
    unused.assert_not_awaited()
    errors = [r for r in caplog.records if r.name == "discord_bday_bot" and r.levelname == "ERROR"]
    assert len(errors) == 1 and "birthday me" in errors[0].getMessage()
    assert "disk gone" in str(errors[0].exc_info[1])


async def test_a_failure_to_send_the_apology_is_only_logged(monkeypatch, caplog):
    interaction = FailingInteraction(responded=False)
    interaction.response.send_message.side_effect = OSError("network down")

    await run_failing_command(monkeypatch, interaction)

    messages = [r.getMessage() for r in caplog.records if r.name == "discord_bday_bot"]
    assert "could not tell the user that the command failed" in messages


@pytest.mark.parametrize("guild_id", [None, 42], ids=["global", "one-server"])
async def test_setup_hook_syncs_the_commands_and_starts_the_scheduler(monkeypatch, guild_id):
    config = _config()
    config.guild_id = guild_id
    bot = build_bot(config)
    start_loop, sync = Mock(), AsyncMock()
    monkeypatch.setattr("bot.scheduler.start_loop", start_loop)
    monkeypatch.setattr(bot.tree, "sync", sync)

    await bot.setup_hook()

    start_loop.assert_called_once_with(bot, config)
    sync.assert_awaited_once()
    synced_to = sync.await_args.kwargs.get("guild")
    assert (synced_to.id if synced_to else None) == guild_id


def test_run_leaves_logging_to_this_module(monkeypatch):
    calls = []
    monkeypatch.setenv("DISCORD_BOT_TOKEN", "token")
    monkeypatch.setattr("dotenv.load_dotenv", lambda: None)
    monkeypatch.setattr(
        "discord.ext.commands.Bot.run", lambda self, token, **options: calls.append((token, options))
    )

    run()

    assert calls == [("token", {"log_handler": None})]
