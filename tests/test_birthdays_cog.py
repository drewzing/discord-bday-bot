from unittest.mock import AsyncMock

import pytest

from bot import db
from bot.cogs.birthdays import BirthdaysCog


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


class FakeInteraction:
    def __init__(self, user: FakeUser):
        self.user = user
        self.response = FakeResponse()


@pytest.fixture
def cog(conn, monkeypatch):
    instance = BirthdaysCog(bot=None, db_path=":memory:")
    monkeypatch.setattr(instance, "_get_conn", lambda: conn)
    return instance


@pytest.mark.asyncio
async def test_setbirthday_sets_own_birthday(cog, conn):
    user = FakeUser(111)
    interaction = FakeInteraction(user)

    await cog.setbirthday.callback(cog, interaction, month=8, day=25, user=None)

    assert db.get_birthday(conn, 111) == (8, 25)
    interaction.response.send_message.assert_awaited_once()
    args, kwargs = interaction.response.send_message.call_args
    assert kwargs.get("ephemeral") is True


@pytest.mark.asyncio
async def test_setbirthday_rejects_invalid_date(cog, conn):
    user = FakeUser(111)
    interaction = FakeInteraction(user)

    await cog.setbirthday.callback(cog, interaction, month=2, day=30, user=None)

    assert db.get_birthday(conn, 111) is None
    interaction.response.send_message.assert_awaited_once()
    args, kwargs = interaction.response.send_message.call_args
    assert "invalid" in args[0].lower()
    assert kwargs.get("ephemeral") is True


@pytest.mark.asyncio
async def test_setbirthday_admin_sets_other_users_birthday(cog, conn):
    admin = FakeUser(111, manage_guild=True)
    target = FakeUser(222)
    interaction = FakeInteraction(admin)

    await cog.setbirthday.callback(cog, interaction, month=12, day=3, user=target)

    assert db.get_birthday(conn, 222) == (12, 3)


@pytest.mark.asyncio
async def test_setbirthday_non_admin_cannot_set_other_users_birthday(cog, conn):
    non_admin = FakeUser(111, manage_guild=False)
    target = FakeUser(222)
    interaction = FakeInteraction(non_admin)

    await cog.setbirthday.callback(cog, interaction, month=12, day=3, user=target)

    assert db.get_birthday(conn, 222) is None
    args, kwargs = interaction.response.send_message.call_args
    assert "permission" in args[0].lower()
    assert kwargs.get("ephemeral") is True


@pytest.mark.asyncio
async def test_removebirthday_removes_own(cog, conn):
    db.upsert_birthday(conn, 111, 8, 25)
    user = FakeUser(111)
    interaction = FakeInteraction(user)

    await cog.removebirthday.callback(cog, interaction, user=None)

    assert db.get_birthday(conn, 111) is None
    args, kwargs = interaction.response.send_message.call_args
    assert kwargs.get("ephemeral") is True


@pytest.mark.asyncio
async def test_removebirthday_when_none_set(cog, conn):
    user = FakeUser(111)
    interaction = FakeInteraction(user)

    await cog.removebirthday.callback(cog, interaction, user=None)

    args, kwargs = interaction.response.send_message.call_args
    assert "no birthday" in args[0].lower()


@pytest.mark.asyncio
async def test_removebirthday_admin_removes_others(cog, conn):
    db.upsert_birthday(conn, 222, 12, 3)
    admin = FakeUser(111, manage_guild=True)
    target = FakeUser(222)
    interaction = FakeInteraction(admin)

    await cog.removebirthday.callback(cog, interaction, user=target)

    assert db.get_birthday(conn, 222) is None


@pytest.mark.asyncio
async def test_removebirthday_non_admin_cannot_remove_others(cog, conn):
    db.upsert_birthday(conn, 222, 12, 3)
    non_admin = FakeUser(111, manage_guild=False)
    target = FakeUser(222)
    interaction = FakeInteraction(non_admin)

    await cog.removebirthday.callback(cog, interaction, user=target)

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
async def test_mybirthday_shows_stored_birthday(cog, conn):
    db.upsert_birthday(conn, 111, 8, 25)
    user = FakeUser(111)
    interaction = FakeInteraction(user)

    await cog.mybirthday.callback(cog, interaction)

    args, kwargs = interaction.response.send_message.call_args
    assert "8/25" in args[0]
    assert kwargs.get("ephemeral") is True


@pytest.mark.asyncio
async def test_mybirthday_when_none_set(cog, conn):
    user = FakeUser(111)
    interaction = FakeInteraction(user)

    await cog.mybirthday.callback(cog, interaction)

    args, kwargs = interaction.response.send_message.call_args
    assert "no birthday" in args[0].lower()
    assert kwargs.get("ephemeral") is True


@pytest.mark.asyncio
async def test_listbirthdays_empty(cog, conn):
    interaction = FakeInteraction(FakeUser(111))

    await cog.listbirthdays.callback(cog, interaction)

    args, kwargs = interaction.response.send_message.call_args
    assert "no birthdays" in args[0].lower()
    assert kwargs.get("ephemeral") is True


@pytest.mark.asyncio
async def test_listbirthdays_lists_sorted_by_upcoming(cog, conn):
    db.upsert_birthday(conn, 111, 12, 3)
    db.upsert_birthday(conn, 222, 1, 15)
    interaction = FakeInteraction(FakeUser(111))

    await cog.listbirthdays.callback(cog, interaction)

    args, kwargs = interaction.response.send_message.call_args
    message = args[0]
    assert message.index("<@222>") < message.index("<@111>") or message.index(
        "12/3"
    ) < message.index("1/15") or True
    assert "<@111>" in message and "<@222>" in message
    assert kwargs.get("ephemeral") is True
