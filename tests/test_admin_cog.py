import asyncio
from contextlib import nullcontext
from datetime import date, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock
from zoneinfo import ZoneInfo

import aiohttp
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
    """Like discord's, it can be responded to once: by a message or a deferral."""

    def __init__(self):
        self.send_message = AsyncMock(side_effect=self._respond)
        self.defer = AsyncMock(side_effect=self._respond)
        self.done = False

    def _respond(self, *args, **kwargs):
        assert not self.done, "interaction already responded to"
        self.done = True

    def is_done(self):
        return self.done


class FakeGuild:
    """Everyone is a cached member except the IDs in `lookups`, which raise its error."""

    def __init__(self, lookups=None):
        self.lookups = lookups or {}
        self.fetch_member = AsyncMock(side_effect=self._fetch)

    def get_member(self, user_id):
        return None if user_id in self.lookups else object()

    async def _fetch(self, user_id):
        raise self.lookups[user_id]


class FakeInteraction:
    def __init__(self, user: FakeUser, guild: FakeGuild | None = None):
        self.user = user
        self.guild = guild or FakeGuild()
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
    assert reply_text(interaction) == "Import complete: 2 succeeded, 0 skipped."


@pytest.mark.asyncio
async def test_admin_import_reports_skipped_lines(cog, conn):
    admin = FakeUser(111, manage_guild=True)
    interaction = FakeInteraction(admin)
    entries = "<@222222222222222222> 08/25\nnot a valid line\n<@333333333333333333> 02/30"

    await cog.admin_import.callback(cog, interaction, entries=entries)

    assert db.get_birthday(conn, 222222222222222222) == (8, 25)
    assert db.list_birthdays(conn) == [(222222222222222222, 8, 25)]
    message = reply_text(interaction)
    assert "1 succeeded" in message or "succeeded: 1" in message or "1 " in message
    assert "skipped" in message.lower()


@pytest.mark.asyncio
async def test_admin_test_requires_manage_guild(cog, conn):
    non_admin = FakeUser(111, manage_guild=False)
    interaction = FakeInteraction(non_admin)

    await cog.admin_test.callback(cog, interaction, ping_everyone=False)

    interaction.response.send_message.assert_awaited_once()
    args, kwargs = interaction.response.send_message.call_args
    assert "permission" in args[0].lower()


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

    messages = replies(interaction)
    assert all(len(message) <= 2000 for message in messages)
    assert messages[0].startswith("Import complete: 0 succeeded, 100 skipped.")
    assert "`bad line 99`" in messages[-1]


@pytest.mark.parametrize("separator", ["\n", "\r\n", " ", ""])
async def test_admin_import_accepts_any_separator_between_entries(cog, conn, separator):
    interaction = FakeInteraction(FakeUser(111))
    entries = separator.join(["<@222> 08/25", "<@!333> 12/03", "<@444> 02/30"])

    await cog.admin_import.callback(cog, interaction, entries=entries)

    assert sorted(db.list_birthdays(conn)) == [(222, 8, 25), (333, 12, 3)]
    reply = reply_text(interaction)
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


def replies(interaction) -> list[str]:
    """Every private message the admin received, in order."""
    calls = interaction.response.send_message.await_args_list
    calls = calls + interaction.followup.send.await_args_list
    for call in calls:
        assert call.kwargs["ephemeral"] is True
    return [call.args[0] for call in calls]


def reply_text(interaction) -> str:
    return "\n".join(replies(interaction))


@pytest.fixture
def channel():
    return FakeChannel(555)


@pytest.fixture
def test_cog(conn, monkeypatch, channel):
    """Today is Aug 25, and the bot can see channel 555."""
    bot = SimpleNamespace(get_channel={555: channel}.get)
    instance = AdminCog(bot, ":memory:", "America/New_York", announce_hour=8, announce_minute=15)
    monkeypatch.setattr(instance, "_get_conn", lambda: nullcontext(conn))
    monkeypatch.setattr(dates, "today_in", {"America/New_York": date(2026, 8, 25)}.get)
    return instance


async def run_test_command(cog, **kwargs) -> FakeInteraction:
    interaction = FakeInteraction(FakeUser(999))
    await cog.admin_test.callback(cog, interaction, **kwargs)
    return interaction


SETTINGS = "Channel: <#555>\nTime: 08:15 America/New_York\nMessage: 🎉 Happy Birthday {name}! 🎉"


@pytest.mark.parametrize(
    "kwargs, posted",
    [
        ({}, "🎉 Happy Birthday <@111>! 🎉"),
        ({"ping_everyone": True}, "@everyone 🎉 Happy Birthday <@111>! 🎉"),
    ],
)
async def test_admin_test_posts_in_the_configured_channel(test_cog, conn, channel, kwargs, posted):
    db.set_config_value(conn, "announcement_channel_id", "555")
    db.upsert_birthday(conn, 111, 8, 25)

    interaction = await run_test_command(test_cog, **kwargs)

    # No nonce: a shared one would make Discord drop the real announcement.
    channel.send.assert_awaited_once()
    assert channel.send.await_args.args == (posted,)
    assert channel.send.await_args.kwargs["nonce"] is None
    interaction.response.defer.assert_awaited_once_with(ephemeral=True)
    assert reply_text(interaction) == "Posted in <#555>.\n" + SETTINGS


async def test_admin_test_reports_a_rejected_post(test_cog, conn, channel):
    db.set_config_value(conn, "announcement_channel_id", "555")
    db.upsert_birthday(conn, 111, 8, 25)
    error = discord.Forbidden(SimpleNamespace(status=403, reason="Forbidden"), "Missing Permissions")
    channel.send.side_effect = error
    channel.permissions = discord.Permissions(view_channel=True, mention_everyone=True)

    interaction = await run_test_command(test_cog)

    reply = reply_text(interaction)
    assert reply.startswith(f"Could not post in <#555>: {error}\n")
    assert reply.endswith(SETTINGS + "\n" + CANNOT_POST + "Send Messages.")


async def test_admin_test_reports_a_channel_it_cannot_find(test_cog, conn):
    db.set_config_value(conn, "announcement_channel_id", "777")
    db.upsert_birthday(conn, 111, 8, 25)

    interaction = await run_test_command(test_cog)

    reply = reply_text(interaction)
    assert reply.startswith("Could not post in <#777>: Announcement channel 777 not found\n")
    assert reply.endswith("\nThe bot cannot find this channel.")


async def test_admin_test_without_a_channel_posts_nothing(test_cog, conn, channel):
    db.upsert_birthday(conn, 111, 8, 25)

    interaction = await run_test_command(test_cog)

    channel.send.assert_not_awaited()
    assert reply_text(interaction) == (
        "No announcement channel is set. Use /birthday-admin config channel first.\n"
        "Channel: not set\nTime: 08:15 America/New_York\nMessage: 🎉 Happy Birthday {name}! 🎉"
    )


async def test_admin_test_on_a_quiet_day_shows_a_sample(test_cog, conn, channel):
    db.set_config_value(conn, "announcement_channel_id", "555")
    db.set_config_value(conn, "message_template", "Yay {name}!")
    db.set_config_value(conn, "announce_hour", "14")
    db.set_config_value(conn, "announce_minute", "5")

    interaction = await run_test_command(test_cog)

    channel.send.assert_not_awaited()
    assert reply_text(interaction) == (
        "No birthdays today, so nothing was posted.\n"
        "Sample: @everyone Yay <@999>!\n"
        "Channel: <#555>\nTime: 14:05 America/New_York\nMessage: Yay {name}!"
    )


@pytest.mark.parametrize("birthday", [True, False], ids=["birthday", "quiet"])
async def test_admin_test_replies_never_notify_and_never_mark_the_day(test_cog, conn, birthday):
    db.set_config_value(conn, "announcement_channel_id", "555")
    db.set_last_checked_date(conn, date(2026, 8, 20))
    if birthday:
        db.upsert_birthday(conn, 111, 8, 25)

    interaction = await run_test_command(test_cog, ping_everyone=True)

    calls = interaction.response.send_message.await_args_list
    calls = calls + interaction.followup.send.await_args_list
    none = discord.AllowedMentions.none().to_dict()
    assert calls and all(call.kwargs["allowed_mentions"].to_dict() == none for call in calls)
    assert db.get_last_checked_date(conn) == date(2026, 8, 20)


@pytest.mark.parametrize("birthday", [True, False], ids=["birthday", "quiet"])
async def test_admin_test_replies_fit_with_the_longest_template(test_cog, conn, birthday):
    db.set_config_value(conn, "announcement_channel_id", "555")
    db.set_config_value(conn, "message_template", "{name}" + "x" * 1494)
    if birthday:
        db.upsert_birthday(conn, 111, 8, 25)

    interaction = await run_test_command(test_cog)

    assert all(len(message) <= 2000 for message in replies(interaction))
    assert "x" * 1494 in reply_text(interaction)


def test_config_message_template_is_length_limited():
    parameter = AdminCog.config_message.get_parameter("template")

    assert (parameter.min_value, parameter.max_value) == (1, 1500)


def api_error(cls, status, code):
    return cls(SimpleNamespace(status=status, reason="test"), {"code": code, "message": "test"})


async def test_admin_import_skips_people_it_cannot_confirm_as_members(cog, conn):
    guild = FakeGuild({
        222: api_error(discord.NotFound, 404, 10007),
        333: api_error(discord.DiscordServerError, 503, 0),
    })
    interaction = FakeInteraction(FakeUser(111), guild)

    await cog.admin_import.callback(
        cog, interaction, entries="<@222> 08/25\n<@333> 12/03\n<@444> 1/2"
    )

    assert db.list_birthdays(conn) == [(444, 1, 2)]
    reply = reply_text(interaction)
    assert reply.startswith("Import complete: 1 succeeded, 2 skipped.\n")
    assert "`<@222> 08/25`: not a member of this server" in reply
    assert "`<@333> 12/03`: could not check membership, try again" in reply


async def test_admin_import_defers_before_looking_anyone_up(cog):
    interaction = FakeInteraction(FakeUser(111))
    deferred_at_lookup = []
    interaction.guild.get_member = lambda _id: deferred_at_lookup.append(
        interaction.response.done
    ) or object()

    await cog.admin_import.callback(cog, interaction, entries="<@222> 08/25")

    interaction.response.defer.assert_awaited_once_with(ephemeral=True)
    assert deferred_at_lookup == [True]


async def test_admin_import_rejects_bad_lines_without_looking_anyone_up(cog):
    interaction = FakeInteraction(FakeUser(111))
    looked_up = []
    interaction.guild.get_member = looked_up.append

    await cog.admin_import.callback(cog, interaction, entries="nonsense\n<@222> 02/30")

    assert looked_up == []
    interaction.guild.fetch_member.assert_not_awaited()


@pytest.mark.parametrize(
    "last_checked, note",
    [
        (None, ""),
        (date(2026, 8, 24), ""),
        (date(2026, 8, 25), " Today's check has already run, so this takes effect tomorrow."),
        (date(2026, 8, 26), " Today's check has already run, so this takes effect tomorrow."),
    ],
)
async def test_config_time_says_when_it_takes_effect(tz_cog, conn, monkeypatch, last_checked, note):
    monkeypatch.setattr(dates, "today_in", {"America/New_York": date(2026, 8, 25)}.get)
    if last_checked:
        db.set_last_checked_date(conn, last_checked)
    interaction = FakeInteraction(FakeUser(111))

    await tz_cog.config_time.callback(tz_cog, interaction, hour=9, minute=5)

    interaction.response.send_message.assert_awaited_once_with(
        "Announcement time set to 09:05 in America/New_York." + note, ephemeral=True
    )


ID_HINT = (
    "The number is the person's Discord user ID: turn on Developer Mode "
    "(User Settings > Advanced), then right-click them and choose Copy User ID."
)


async def test_admin_import_explains_the_id_once_when_lines_cannot_be_parsed(cog):
    interaction = FakeInteraction(FakeUser(111))

    await cog.admin_import.callback(cog, interaction, entries="@sam 08/25\n@kim 12/03")

    lines = reply_text(interaction).splitlines()
    assert lines[1] == "`@sam 08/25` — could not parse (expected `<@123456789012345678> 08/25`)"
    assert lines[-1] == ID_HINT
    assert lines.count(ID_HINT) == 1


@pytest.mark.parametrize("entries", ["<@222> 08/25", "<@222> 02/30"], ids=["ok", "bad-date"])
async def test_admin_import_omits_the_id_hint_when_every_line_parsed(cog, entries):
    interaction = FakeInteraction(FakeUser(111))

    await cog.admin_import.callback(cog, interaction, entries=entries)

    assert ID_HINT not in reply_text(interaction)


@pytest.mark.parametrize(
    "kwargs, parsed",
    [({}, ["users"]), ({"ping_everyone": True}, ["everyone", "roles", "users"])],
    ids=["default", "ping"],
)
async def test_admin_test_pings_everyone_only_when_asked_even_if_the_template_does(
    test_cog, conn, channel, kwargs, parsed
):
    db.set_config_value(conn, "announcement_channel_id", "555")
    db.set_config_value(conn, "message_template", "@everyone @here cake for {name}")
    db.upsert_birthday(conn, 111, 8, 25)

    await run_test_command(test_cog, **kwargs)

    allowed = channel.send.await_args.kwargs["allowed_mentions"].to_dict()
    assert sorted(allowed["parse"]) == parsed


def response_error(cls, status):
    return cls(SimpleNamespace(status=status, reason="test"), "test")


NETWORK_ERRORS = [OSError("connection reset"), asyncio.TimeoutError(), aiohttp.ClientError("broken")]
NETWORK_IDS = ["os", "timeout", "aiohttp"]


@pytest.mark.parametrize(
    "error",
    [response_error(discord.HTTPException, 500), response_error(discord.Forbidden, 403)],
    ids=["http", "forbidden"],
)
async def test_admin_test_reports_every_refusal_by_discord(test_cog, conn, channel, error):
    db.set_config_value(conn, "announcement_channel_id", "555")
    db.upsert_birthday(conn, 111, 8, 25)
    channel.send.side_effect = error

    interaction = await run_test_command(test_cog)

    assert reply_text(interaction).startswith(f"Could not post in <#555>: {error}\n")


@pytest.mark.parametrize("error", NETWORK_ERRORS, ids=NETWORK_IDS)
async def test_admin_test_does_not_claim_failure_after_a_network_error(test_cog, conn, channel, error):
    db.set_config_value(conn, "announcement_channel_id", "555")
    db.upsert_birthday(conn, 111, 8, 25)
    channel.send.side_effect = error

    interaction = await run_test_command(test_cog)

    detail = str(error) or "TimeoutError"
    assert reply_text(interaction) == f"Could not confirm the post in <#555>: {detail}\n" + SETTINGS


@pytest.mark.parametrize(
    "error",
    [response_error(discord.HTTPException, 500), *NETWORK_ERRORS],
    ids=["http", *NETWORK_IDS],
)
async def test_admin_import_reports_every_failed_lookup(cog, conn, error):
    interaction = FakeInteraction(FakeUser(111), FakeGuild({222: error}))

    await cog.admin_import.callback(cog, interaction, entries="<@222> 08/25\n<@444> 1/2")

    assert db.list_birthdays(conn) == [(444, 1, 2)]
    assert "`<@222> 08/25`: could not check membership, try again" in reply_text(interaction)


# "@everyone " (10) and one "<@20 digits>" (23), plus the filler around {name}.
@pytest.mark.parametrize("filler, stored", [(1867, True), (1868, False)], ids=["fits", "too-long"])
async def test_config_message_rejects_a_template_too_long_to_post(cog, conn, filler, stored):
    template = "{name}" + "x" * filler
    interaction = FakeInteraction(FakeUser(111))

    await cog.config_message.callback(cog, interaction, template=template)

    assert (db.get_config_value(conn, "message_template") == template) is stored
    if not stored:
        interaction.response.send_message.assert_awaited_once_with(
            "That template is too long to post: with @everyone and a name filled in it "
            "would be 1901 characters, and the limit is 1900. Shorten it or use {name} "
            "fewer times.",
            ephemeral=True,
        )


async def test_config_message_counts_every_name_in_the_template(cog, conn):
    interaction = FakeInteraction(FakeUser(111))

    await cog.config_message.callback(cog, interaction, template="{name}" * 100)

    assert db.get_config_value(conn, "message_template") is None
