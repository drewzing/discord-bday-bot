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
