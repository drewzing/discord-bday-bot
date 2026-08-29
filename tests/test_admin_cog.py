from unittest.mock import AsyncMock

import pytest

from bot import db
from bot.cogs.admin import AdminCog


class FakeGuildPermissions:
    def __init__(self, manage_guild: bool):
        self.manage_guild = manage_guild


class FakeUser:
    def __init__(self, user_id: int, manage_guild: bool = True):
        self.id = user_id
        self.mention = f"<@{user_id}>"
        self.guild_permissions = FakeGuildPermissions(manage_guild)


class FakeChannel:
    def __init__(self, channel_id: int):
        self.id = channel_id
        self.mention = f"<#{channel_id}>"
        self.send = AsyncMock()


class FakeResponse:
    def __init__(self):
        self.send_message = AsyncMock()


class FakeInteraction:
    def __init__(self, user: FakeUser):
        self.user = user
        self.response = FakeResponse()


@pytest.fixture
def cog(conn, monkeypatch):
    instance = AdminCog(bot=None, db_path=":memory:")
    monkeypatch.setattr(instance, "_get_conn", lambda: conn)
    return instance


@pytest.mark.asyncio
async def test_setchannel_requires_manage_guild(cog, conn):
    non_admin = FakeUser(111, manage_guild=False)
    interaction = FakeInteraction(non_admin)
    channel = FakeChannel(555)

    await cog.setchannel.callback(cog, interaction, channel=channel)

    assert db.get_config_value(conn, "announcement_channel_id") is None
    args, kwargs = interaction.response.send_message.call_args
    assert "permission" in args[0].lower()


@pytest.mark.asyncio
async def test_setchannel_stores_channel_id(cog, conn):
    admin = FakeUser(111, manage_guild=True)
    interaction = FakeInteraction(admin)
    channel = FakeChannel(555)

    await cog.setchannel.callback(cog, interaction, channel=channel)

    assert db.get_config_value(conn, "announcement_channel_id") == "555"
    args, kwargs = interaction.response.send_message.call_args
    assert "555" in args[0] or "<#555>" in args[0]


@pytest.mark.asyncio
async def test_setmessage_requires_manage_guild(cog, conn):
    non_admin = FakeUser(111, manage_guild=False)
    interaction = FakeInteraction(non_admin)

    await cog.setmessage.callback(cog, interaction, template="Hi {name}!")

    assert db.get_config_value(conn, "message_template") is None


@pytest.mark.asyncio
async def test_setmessage_rejects_template_without_placeholder(cog, conn):
    admin = FakeUser(111, manage_guild=True)
    interaction = FakeInteraction(admin)

    await cog.setmessage.callback(cog, interaction, template="Happy Birthday!")

    assert db.get_config_value(conn, "message_template") is None
    args, kwargs = interaction.response.send_message.call_args
    assert "{name}" in args[0]


@pytest.mark.asyncio
async def test_setmessage_stores_valid_template(cog, conn):
    admin = FakeUser(111, manage_guild=True)
    interaction = FakeInteraction(admin)

    await cog.setmessage.callback(cog, interaction, template="Hi {name}!")

    assert db.get_config_value(conn, "message_template") == "Hi {name}!"
