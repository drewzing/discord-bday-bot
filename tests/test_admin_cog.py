from contextlib import nullcontext
from datetime import date, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock
from zoneinfo import ZoneInfo

import discord
import pytest

from bot import dates, db
from bot.cogs.admin import AdminCog, parse_import_line, split_import_entries
from tests.conftest import is_closed


class FakeGuildPermissions:
    def __init__(self, manage_guild: bool):
        self.manage_guild = manage_guild


class FakeUser:
    def __init__(self, user_id: int, manage_guild: bool = True):
        self.id = user_id
        self.mention = f"<@{user_id}>"
        self.guild_permissions = FakeGuildPermissions(manage_guild)


ALL_NEEDED = {"view_channel": True, "send_messages": True, "mention_everyone": True}


class FakeChannel:
    def __init__(self, channel_id: int, **denied: bool):
        self.id = channel_id
        self.mention = f"<#{channel_id}>"
        self.send = AsyncMock()
        self.guild = SimpleNamespace(me=object())
        self.permissions = discord.Permissions(**{**ALL_NEEDED, **denied})

    def permissions_for(self, member):
        assert member is self.guild.me
        return self.permissions


class FakeResponse:
    def __init__(self):
        self.send_message = AsyncMock()


class FakeInteraction:
    def __init__(self, user: FakeUser):
        self.user = user
        self.response = FakeResponse()
        self.followup = SimpleNamespace(send=AsyncMock())


@pytest.fixture
def cog(conn, monkeypatch):
    instance = AdminCog(bot=None, db_path=":memory:")
    monkeypatch.setattr(instance, "_get_conn", lambda: nullcontext(conn))
    return instance


@pytest.fixture
def tz_cog(conn, monkeypatch):
    instance = AdminCog(bot=None, db_path=":memory:", timezone="America/New_York")
    monkeypatch.setattr(instance, "_get_conn", lambda: nullcontext(conn))
    return instance


@pytest.mark.asyncio
async def test_config_channel_requires_manage_guild(cog, conn):
    non_admin = FakeUser(111, manage_guild=False)
    interaction = FakeInteraction(non_admin)
    channel = FakeChannel(555)

    await cog.config_channel.callback(cog, interaction, channel=channel)

    assert db.get_config_value(conn, "announcement_channel_id") is None
    args, kwargs = interaction.response.send_message.call_args
    assert "permission" in args[0].lower()


@pytest.mark.asyncio
async def test_config_channel_stores_channel_id(cog, conn):
    admin = FakeUser(111, manage_guild=True)
    interaction = FakeInteraction(admin)
    channel = FakeChannel(555)

    await cog.config_channel.callback(cog, interaction, channel=channel)

    assert db.get_config_value(conn, "announcement_channel_id") == "555"
    args, kwargs = interaction.response.send_message.call_args
    assert "555" in args[0] or "<#555>" in args[0]


@pytest.mark.asyncio
async def test_config_message_requires_manage_guild(cog, conn):
    non_admin = FakeUser(111, manage_guild=False)
    interaction = FakeInteraction(non_admin)

    await cog.config_message.callback(cog, interaction, template="Hi {name}!")

    assert db.get_config_value(conn, "message_template") is None


@pytest.mark.asyncio
async def test_config_message_rejects_template_without_placeholder(cog, conn):
    admin = FakeUser(111, manage_guild=True)
    interaction = FakeInteraction(admin)

    await cog.config_message.callback(cog, interaction, template="Happy Birthday!")

    assert db.get_config_value(conn, "message_template") is None
    args, kwargs = interaction.response.send_message.call_args
    assert "{name}" in args[0]


@pytest.mark.asyncio
async def test_config_message_stores_valid_template(cog, conn):
    admin = FakeUser(111, manage_guild=True)
    interaction = FakeInteraction(admin)

    await cog.config_message.callback(cog, interaction, template="Hi {name}!")

    assert db.get_config_value(conn, "message_template") == "Hi {name}!"


@pytest.mark.asyncio
async def test_config_time_requires_manage_guild(cog, conn):
    non_admin = FakeUser(111, manage_guild=False)
    interaction = FakeInteraction(non_admin)

    await cog.config_time.callback(cog, interaction, hour=9, minute=0)

    assert db.get_config_value(conn, "announce_hour") is None
    args, kwargs = interaction.response.send_message.call_args
    assert "permission" in args[0].lower()


@pytest.mark.asyncio
async def test_config_time_stores_hour_and_minute(cog, conn):
    admin = FakeUser(111, manage_guild=True)
    interaction = FakeInteraction(admin)

    await cog.config_time.callback(cog, interaction, hour=14, minute=30)

    assert db.get_config_value(conn, "announce_hour") == "14"
    assert db.get_config_value(conn, "announce_minute") == "30"


@pytest.mark.asyncio
async def test_config_time_minute_defaults_to_zero(cog, conn):
    admin = FakeUser(111, manage_guild=True)
    interaction = FakeInteraction(admin)

    await cog.config_time.callback(cog, interaction, hour=9)

    assert db.get_config_value(conn, "announce_hour") == "9"
    assert db.get_config_value(conn, "announce_minute") == "0"


@pytest.mark.asyncio
async def test_config_time_reply_states_configured_timezone(tz_cog, conn):
    admin = FakeUser(111, manage_guild=True)
    interaction = FakeInteraction(admin)

    await tz_cog.config_time.callback(tz_cog, interaction, hour=9, minute=5)

    args, kwargs = interaction.response.send_message.call_args
    assert "09:05" in args[0]
    assert "America/New_York" in args[0]


def test_parse_import_line_valid():
    assert parse_import_line("<@111111111111111111> 08/25") == (
        111111111111111111,
        8,
        25,
    )


def test_parse_import_line_rejects_bad_format():
    assert parse_import_line("111111111111111111 08/25") is None


def test_parse_import_line_rejects_bad_date_syntax():
    assert parse_import_line("<@111111111111111111> August 25") is None


@pytest.mark.asyncio
async def test_admin_import_requires_manage_guild(cog, conn):
    non_admin = FakeUser(111, manage_guild=False)
    interaction = FakeInteraction(non_admin)

    await cog.admin_import.callback(
        cog, interaction, entries="<@222222222222222222> 08/25"
    )

    assert db.list_birthdays(conn) == []


@pytest.mark.asyncio
async def test_admin_import_upserts_valid_lines_and_reports_summary(cog, conn):
    admin = FakeUser(111, manage_guild=True)
    interaction = FakeInteraction(admin)
    entries = "<@222222222222222222> 08/25\n<@333333333333333333> 12/03"

    await cog.admin_import.callback(cog, interaction, entries=entries)

    assert db.get_birthday(conn, 222222222222222222) == (8, 25)
    assert db.get_birthday(conn, 333333333333333333) == (12, 3)
    args, kwargs = interaction.response.send_message.call_args
    assert "2" in args[0]


@pytest.mark.asyncio
async def test_admin_import_reports_skipped_lines(cog, conn):
    admin = FakeUser(111, manage_guild=True)
    interaction = FakeInteraction(admin)
    entries = "<@222222222222222222> 08/25\nnot a valid line\n<@333333333333333333> 02/30"

    await cog.admin_import.callback(cog, interaction, entries=entries)

    assert db.get_birthday(conn, 222222222222222222) == (8, 25)
    assert db.list_birthdays(conn) == [(222222222222222222, 8, 25)]
    args, kwargs = interaction.response.send_message.call_args
    message = args[0]
    assert "1 succeeded" in message or "succeeded: 1" in message or "1 " in message
    assert "skipped" in message.lower()


@pytest.mark.asyncio
async def test_admin_test_requires_manage_guild(cog, conn):
    non_admin = FakeUser(111, manage_guild=False)
    interaction = FakeInteraction(non_admin)

    await cog.admin_test.callback(cog, interaction, silent=False)

    interaction.response.send_message.assert_awaited_once()
    args, kwargs = interaction.response.send_message.call_args
    assert "permission" in args[0].lower()


@pytest.mark.asyncio
async def test_admin_test_no_match_reports_nothing_to_announce(cog, conn):
    admin = FakeUser(111, manage_guild=True)
    interaction = FakeInteraction(admin)

    await cog.admin_test.callback(cog, interaction, silent=False)

    args, kwargs = interaction.response.send_message.call_args
    assert "no birthdays today" in args[0].lower()


@pytest.mark.asyncio
async def test_admin_test_not_silent_includes_everyone(cog, conn):
    today = datetime.now(ZoneInfo("UTC")).date()
    db.upsert_birthday(conn, 111, today.month, today.day)
    admin = FakeUser(111, manage_guild=True)
    interaction = FakeInteraction(admin)

    await cog.admin_test.callback(cog, interaction, silent=False)

    args, kwargs = interaction.response.send_message.call_args
    assert args[0].startswith("@everyone")


@pytest.mark.asyncio
async def test_admin_test_silent_omits_everyone(cog, conn):
    today = datetime.now(ZoneInfo("UTC")).date()
    db.upsert_birthday(conn, 111, today.month, today.day)
    admin = FakeUser(111, manage_guild=True)
    interaction = FakeInteraction(admin)

    await cog.admin_test.callback(cog, interaction, silent=True)

    args, kwargs = interaction.response.send_message.call_args
    assert not args[0].startswith("@everyone")
    assert "<@111>" in args[0]


async def test_admin_test_uses_configured_timezone(tz_cog, conn, monkeypatch):
    # 21:00 on Aug 25 in New York is already Aug 26 in UTC.
    monkeypatch.setattr(dates, "today_in", {"America/New_York": date(2026, 8, 25)}.get)
    db.upsert_birthday(conn, 111, 8, 25)
    interaction = FakeInteraction(FakeUser(999))

    await tz_cog.admin_test.callback(tz_cog, interaction, silent=True)

    assert "<@111>" in interaction.response.send_message.call_args.args[0]


@pytest.mark.parametrize(
    "command, kwargs",
    [
        ("config_channel", {"channel": FakeChannel(555)}),
        ("config_message", {"template": "Hi {name}!"}),
        ("config_time", {"hour": 9}),
        ("admin_import", {"entries": "<@222> 08/25"}),
        ("admin_test", {}),
    ],
)
async def test_commands_close_their_connection(tmp_path, opened, command, kwargs):
    cog = AdminCog(bot=None, db_path=str(tmp_path / "bot.db"))

    await getattr(cog, command).callback(cog, FakeInteraction(FakeUser(111)), **kwargs)

    assert [is_closed(connection) for connection in opened] == [True]


async def test_admin_import_splits_long_skip_summary(cog):
    interaction = FakeInteraction(FakeUser(111))
    entries = "\n".join(f"bad line {i}" for i in range(100))

    await cog.admin_import.callback(cog, interaction, entries=entries)

    messages = [interaction.response.send_message.call_args.args[0]]
    messages += [call.args[0] for call in interaction.followup.send.await_args_list]
    assert all(len(message) <= 2000 for message in messages)
    assert messages[0].startswith("Import complete: 0 succeeded, 100 skipped.")
    assert "`bad line 99`" in messages[-1]


@pytest.mark.parametrize("separator", ["\n", "\r\n", " ", ""])
async def test_admin_import_accepts_any_separator_between_entries(cog, conn, separator):
    interaction = FakeInteraction(FakeUser(111))
    entries = separator.join(["<@222> 08/25", "<@!333> 12/03", "<@444> 02/30"])

    await cog.admin_import.callback(cog, interaction, entries=entries)

    assert sorted(db.list_birthdays(conn)) == [(222, 8, 25), (333, 12, 3)]
    reply = interaction.response.send_message.call_args.args[0]
    assert reply.startswith("Import complete: 2 succeeded, 1 skipped.")
    assert "<@444> 02/30" in reply and "invalid date" in reply


def test_split_import_entries_keeps_unparseable_text_visible():
    assert split_import_entries("hello <@1> 08/25/1990 <@2>\n\n<@3> 1/2") == [
        "hello",
        "<@1> 08/25/1990",
        "<@2>",
        "<@3> 1/2",
    ]


CANNOT_POST = "The bot cannot post there yet. In the channel's permission settings, allow it: "


@pytest.mark.parametrize(
    "denied, problem",
    [
        ({}, None),
        ({"view_channel": False}, CANNOT_POST + "View Channel."),
        ({"send_messages": False}, CANNOT_POST + "Send Messages."),
        (
            {"mention_everyone": False},
            "The bot can post there, but @everyone will not notify anyone until it is "
            "allowed: Mention Everyone.",
        ),
        (
            {"view_channel": False, "send_messages": False, "mention_everyone": False},
            CANNOT_POST + "View Channel, Send Messages, Mention Everyone.",
        ),
        (
            {"send_messages": False, "mention_everyone": False},
            CANNOT_POST + "Send Messages, Mention Everyone.",
        ),
    ],
)
async def test_config_channel_saves_and_reports_missing_permissions(cog, conn, denied, problem):
    interaction = FakeInteraction(FakeUser(111))

    await cog.config_channel.callback(cog, interaction, channel=FakeChannel(555, **denied))

    assert db.get_config_value(conn, "announcement_channel_id") == "555"
    expected = "Announcement channel set to <#555>."
    if problem:
        expected += "\n" + problem
    interaction.response.send_message.assert_awaited_once_with(expected, ephemeral=True)
