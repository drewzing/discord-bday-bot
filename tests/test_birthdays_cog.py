import inspect
from contextlib import nullcontext
from datetime import date
from types import SimpleNamespace
from unittest.mock import AsyncMock

import discord
import pytest

from bot import dates, db
from bot.cogs.birthdays import BirthdaysCog
from tests.conftest import is_closed


class FakeGuildPermissions:
    def __init__(self, manage_guild: bool):
        self.manage_guild = manage_guild


class FakeUser:
    def __init__(self, user_id: int, manage_guild: bool = False):
        self.id = user_id
        self.mention = f"<@{user_id}>"
        self.guild_permissions = FakeGuildPermissions(manage_guild)


class FakeResponse:
    def __init__(self):
        self.send_message = AsyncMock()

    def is_done(self):
        return False


class FakeInteraction:
    def __init__(self, user: FakeUser):
        self.user = user
        self.response = FakeResponse()
        self.followup = SimpleNamespace(send=AsyncMock())


ONE_SERVER = SimpleNamespace(guilds=[object()])


@pytest.fixture
def cog(conn, monkeypatch):
    instance = BirthdaysCog(bot=ONE_SERVER, db_path=":memory:", timezone="UTC")
    monkeypatch.setattr(instance, "_get_conn", lambda: nullcontext(conn))
    return instance


@pytest.mark.asyncio
async def test_birthday_set_sets_own_birthday(cog, conn):
    user = FakeUser(111)
    interaction = FakeInteraction(user)

    await cog.birthday_set.callback(cog, interaction, month=8, day=25, user=None)

    assert db.get_birthday(conn, 111) == (8, 25)
    interaction.response.send_message.assert_awaited_once()
    args, kwargs = interaction.response.send_message.call_args
    assert kwargs.get("ephemeral") is True


@pytest.mark.asyncio
async def test_birthday_set_rejects_invalid_date(cog, conn):
    user = FakeUser(111)
    interaction = FakeInteraction(user)

    await cog.birthday_set.callback(cog, interaction, month=2, day=30, user=None)

    assert db.get_birthday(conn, 111) is None
    interaction.response.send_message.assert_awaited_once()
    args, kwargs = interaction.response.send_message.call_args
    assert "invalid" in args[0].lower()
    assert kwargs.get("ephemeral") is True


@pytest.mark.asyncio
async def test_birthday_set_admin_sets_other_users_birthday(cog, conn):
    admin = FakeUser(111, manage_guild=True)
    target = FakeUser(222)
    interaction = FakeInteraction(admin)

    await cog.birthday_set.callback(cog, interaction, month=12, day=3, user=target)

    assert db.get_birthday(conn, 222) == (12, 3)


@pytest.mark.asyncio
async def test_birthday_set_non_admin_cannot_set_other_users_birthday(cog, conn):
    non_admin = FakeUser(111, manage_guild=False)
    target = FakeUser(222)
    interaction = FakeInteraction(non_admin)

    await cog.birthday_set.callback(cog, interaction, month=12, day=3, user=target)

    assert db.get_birthday(conn, 222) is None
    args, kwargs = interaction.response.send_message.call_args
    assert "permission" in args[0].lower()
    assert kwargs.get("ephemeral") is True


@pytest.mark.asyncio
async def test_birthday_remove_removes_own(cog, conn):
    db.upsert_birthday(conn, 111, 8, 25)
    user = FakeUser(111)
    interaction = FakeInteraction(user)

    await cog.birthday_remove.callback(cog, interaction, user=None)

    assert db.get_birthday(conn, 111) is None
    args, kwargs = interaction.response.send_message.call_args
    assert kwargs.get("ephemeral") is True


@pytest.mark.asyncio
async def test_birthday_remove_when_none_set(cog, conn):
    user = FakeUser(111)
    interaction = FakeInteraction(user)

    await cog.birthday_remove.callback(cog, interaction, user=None)

    args, kwargs = interaction.response.send_message.call_args
    assert "no birthday" in args[0].lower()


@pytest.mark.asyncio
async def test_birthday_remove_admin_removes_others(cog, conn):
    db.upsert_birthday(conn, 222, 12, 3)
    admin = FakeUser(111, manage_guild=True)
    target = FakeUser(222)
    interaction = FakeInteraction(admin)

    await cog.birthday_remove.callback(cog, interaction, user=target)

    assert db.get_birthday(conn, 222) is None


@pytest.mark.asyncio
async def test_birthday_remove_non_admin_cannot_remove_others(cog, conn):
    db.upsert_birthday(conn, 222, 12, 3)
    non_admin = FakeUser(111, manage_guild=False)
    target = FakeUser(222)
    interaction = FakeInteraction(non_admin)

    await cog.birthday_remove.callback(cog, interaction, user=target)

    assert db.get_birthday(conn, 222) == (12, 3)
    args, kwargs = interaction.response.send_message.call_args
    assert "permission" in args[0].lower()


@pytest.mark.asyncio
async def test_on_member_remove_deletes_birthday(cog, conn):
    db.upsert_birthday(conn, 111, 8, 25)
    member = FakeUser(111)

    await cog.on_member_remove(member)

    assert db.get_birthday(conn, 111) is None


@pytest.mark.asyncio
async def test_birthday_me_shows_stored_birthday(cog, conn):
    db.upsert_birthday(conn, 111, 8, 25)
    user = FakeUser(111)
    interaction = FakeInteraction(user)

    await cog.birthday_me.callback(cog, interaction)

    args, kwargs = interaction.response.send_message.call_args
    assert "8/25" in args[0]
    assert kwargs.get("ephemeral") is True


@pytest.mark.asyncio
async def test_birthday_me_when_none_set(cog, conn):
    user = FakeUser(111)
    interaction = FakeInteraction(user)

    await cog.birthday_me.callback(cog, interaction)

    args, kwargs = interaction.response.send_message.call_args
    assert "no birthday" in args[0].lower()
    assert kwargs.get("ephemeral") is True


@pytest.mark.asyncio
async def test_birthday_list_empty(cog, conn):
    interaction = FakeInteraction(FakeUser(111))

    await cog.birthday_list.callback(cog, interaction)

    args, kwargs = interaction.response.send_message.call_args
    assert "no birthdays" in args[0].lower()
    assert kwargs.get("ephemeral") is True


@pytest.mark.asyncio
async def test_birthday_list_lists_sorted_by_upcoming(cog, conn, monkeypatch):
    monkeypatch.setattr(dates, "today_in", lambda _timezone: date(2026, 12, 20))
    db.upsert_birthday(conn, 111, 12, 3)  # already past: next year
    db.upsert_birthday(conn, 222, 1, 15)
    db.upsert_birthday(conn, 333, 12, 25)
    interaction = FakeInteraction(FakeUser(111))

    await cog.birthday_list.callback(cog, interaction)

    args, kwargs = interaction.response.send_message.call_args
    message = args[0]
    assert [line.split(":")[0] for line in message.splitlines()] == ["<@333>", "<@222>", "<@111>"]
    assert kwargs.get("ephemeral") is True


async def test_birthday_list_sorts_by_configured_timezone(cog, conn, monkeypatch):
    # 21:00 on Aug 25 in New York is already Aug 26 in UTC.
    monkeypatch.setattr(dates, "today_in", {"America/New_York": date(2026, 8, 25)}.get)
    cog.timezone = "America/New_York"
    db.upsert_birthday(conn, 111, 8, 26)
    db.upsert_birthday(conn, 222, 8, 25)
    interaction = FakeInteraction(FakeUser(111))

    await cog.birthday_list.callback(cog, interaction)

    lines = interaction.response.send_message.call_args.args[0].splitlines()
    assert [line.split(":")[0] for line in lines] == ["<@222>", "<@111>"]


@pytest.mark.parametrize(
    "command, kwargs",
    [
        ("birthday_set", {"month": 8, "day": 25}),
        ("birthday_remove", {}),
        ("birthday_me", {}),
        ("birthday_list", {}),
    ],
)
async def test_commands_close_their_connection(tmp_path, opened, command, kwargs):
    cog = BirthdaysCog(bot=None, db_path=str(tmp_path / "bot.db"), timezone="UTC")

    await getattr(cog, command).callback(cog, FakeInteraction(FakeUser(111)), **kwargs)

    assert [is_closed(connection) for connection in opened] == [True]


async def test_on_member_remove_closes_its_connection(tmp_path, opened):
    cog = BirthdaysCog(bot=ONE_SERVER, db_path=str(tmp_path / "bot.db"), timezone="UTC")

    await cog.on_member_remove(FakeUser(111))

    assert [is_closed(connection) for connection in opened] == [True]


async def test_birthday_list_splits_long_replies(cog, conn):
    user_ids = [10**18 + i for i in range(150)]
    for user_id in user_ids:
        db.upsert_birthday(conn, user_id, 12, 25)
    interaction = FakeInteraction(FakeUser(111))

    await cog.birthday_list.callback(cog, interaction)

    messages = [interaction.response.send_message.call_args.args[0]]
    messages += [call.args[0] for call in interaction.followup.send.await_args_list]
    assert all(len(message) <= 2000 for message in messages)
    assert all(f"<@{user_id}>" in "\n".join(messages) for user_id in user_ids)


async def test_birthday_remove_accepts_someone_who_has_left(cog, conn):
    # Discord hands over a plain User, without guild data, for a non-member.
    db.upsert_birthday(conn, 222, 12, 3)
    interaction = FakeInteraction(FakeUser(111, manage_guild=True))
    departed = SimpleNamespace(id=222, mention="<@222>")

    await cog.birthday_remove.callback(cog, interaction, user=departed)

    assert db.get_birthday(conn, 222) is None


def test_birthday_remove_takes_any_user_but_set_takes_members():
    remove = BirthdaysCog.birthday_remove.get_parameter("user")

    assert "left" in remove.description
    assert inspect.signature(BirthdaysCog.birthday_remove.callback).parameters["user"].annotation == discord.User | None
    assert inspect.signature(BirthdaysCog.birthday_set.callback).parameters["user"].annotation == discord.Member | None


VISIBILITY = " Members can see it in /birthday list, and it is announced on the day."
ALREADY_RAN = " Today's check has already run, so the first announcement will be next year."


@pytest.mark.parametrize(
    "today, birthday, last_checked, already_ran",
    [
        (date(2026, 8, 25), (8, 25), None, False),
        (date(2026, 8, 25), (8, 25), date(2026, 8, 24), False),
        (date(2026, 8, 25), (8, 25), date(2026, 8, 25), True),
        (date(2026, 8, 25), (8, 25), date(2026, 8, 26), True),
        (date(2026, 8, 25), (8, 26), date(2026, 8, 25), False),
        (date(2027, 2, 28), (2, 29), date(2027, 2, 28), True),  # ordinary year
        (date(2028, 2, 28), (2, 29), date(2028, 2, 28), False),  # leap year
    ],
)
async def test_birthday_set_says_who_sees_it_and_when_it_is_too_late_for_today(
    cog, conn, monkeypatch, today, birthday, last_checked, already_ran
):
    cog.timezone = "America/New_York"
    monkeypatch.setattr(dates, "today_in", {"America/New_York": today}.get)
    if last_checked:
        db.set_last_checked_date(conn, last_checked)
    interaction = FakeInteraction(FakeUser(111))
    month, day = birthday

    await cog.birthday_set.callback(cog, interaction, month=month, day=day)

    expected = f"Birthday for <@111> set to {month}/{day}." + VISIBILITY
    if already_ran:
        expected += ALREADY_RAN
    interaction.response.send_message.assert_awaited_once_with(expected, ephemeral=True)


async def test_on_member_remove_keeps_the_birthday_when_in_several_servers(cog, conn, caplog):
    cog.bot = SimpleNamespace(guilds=[object(), object()])
    db.upsert_birthday(conn, 111, 8, 25)

    await cog.on_member_remove(FakeUser(111))

    assert db.get_birthday(conn, 111) == (8, 25)
    assert [record.levelname for record in caplog.records] == ["WARNING"]
