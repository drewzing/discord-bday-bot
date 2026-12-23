import sqlite3
from types import SimpleNamespace
from unittest.mock import AsyncMock

import discord
import pytest

from bot import db
from bot.members import is_member, remove_departed
from tests.conftest import is_closed


def api_error(cls, status, code):
    response = SimpleNamespace(status=status, reason="test")
    return cls(response, {"code": code, "message": "test"})


def unknown_member():
    return api_error(discord.NotFound, 404, 10007)


class FakeGuild:
    """`cached` are in the member cache; `lookups` maps other IDs to fetch_member's error."""

    def __init__(self, cached=(), lookups=None):
        self.cached = set(cached)
        self.lookups = lookups or {}
        self.fetch_member = AsyncMock(side_effect=self._fetch)

    def get_member(self, user_id):
        return object() if user_id in self.cached else None

    async def _fetch(self, user_id):
        error = self.lookups.get(user_id)
        if error:
            raise error
        return object()


class ListLogger:
    def __init__(self):
        self.infos = []
        self.warnings = []
        self.errors = []

    def info(self, msg, *args):
        self.infos.append(msg % args if args else msg)

    def warning(self, msg, *args):
        self.warnings.append(msg % args if args else msg)

    def exception(self, msg, *args):
        self.errors.append(msg % args if args else msg)


def bot_with(guild):
    channels = {555: SimpleNamespace(guild=guild)}
    return SimpleNamespace(get_channel=channels.get, guilds=[guild])


@pytest.fixture
def db_path(tmp_path):
    """Channel 555 is configured; 111 and 222 have birthdays."""
    path = str(tmp_path / "bot.db")
    conn = db.get_connection(path)
    db.set_config_value(conn, "announcement_channel_id", "555")
    db.upsert_birthday(conn, 111, 8, 25)
    db.upsert_birthday(conn, 222, 8, 26)
    conn.close()
    return path


def stored_ids(path):
    conn = db.get_connection(path)
    try:
        return sorted(row[0] for row in db.list_birthdays(conn))
    finally:
        conn.close()


async def test_is_member_trusts_the_cache():
    guild = FakeGuild(cached=[111])

    assert await is_member(guild, 111) is True
    guild.fetch_member.assert_not_awaited()


async def test_is_member_asks_discord_about_uncached_users():
    guild = FakeGuild()

    assert await is_member(guild, 111) is True
    guild.fetch_member.assert_awaited_once_with(111)


@pytest.mark.parametrize("code", [10007, 10013], ids=["unknown-member", "unknown-user"])
async def test_is_member_is_false_only_for_an_unknown_person(code):
    guild = FakeGuild(lookups={111: api_error(discord.NotFound, 404, code)})

    assert await is_member(guild, 111) is False


@pytest.mark.parametrize(
    "error",
    [
        api_error(discord.NotFound, 404, 10004),
        api_error(discord.Forbidden, 403, 50001),
        api_error(discord.DiscordServerError, 503, 0),
        OSError("network down"),
    ],
    ids=["unknown-guild", "forbidden", "server-error", "network"],
)
async def test_is_member_raises_every_other_error(error):
    guild = FakeGuild(lookups={111: error})

    with pytest.raises(type(error)):
        await is_member(guild, 111)


async def test_remove_departed_deletes_only_people_who_left(db_path):
    logger = ListLogger()

    bot = bot_with(FakeGuild(lookups={111: unknown_member()}))

    assert await remove_departed(bot, db_path, logger) is True
    assert stored_ids(db_path) == [222]
    assert len(logger.infos) == 1 and "111" in logger.infos[0]


async def test_remove_departed_keeps_people_who_are_still_there(db_path):
    logger = ListLogger()

    assert await remove_departed(bot_with(FakeGuild(cached=[111])), db_path, logger) is True

    assert stored_ids(db_path) == [111, 222]
    assert logger.infos == [] and logger.errors == []


@pytest.mark.parametrize(
    "error",
    [
        api_error(discord.NotFound, 404, 10004),
        api_error(discord.Forbidden, 403, 50001),
        api_error(discord.DiscordServerError, 503, 0),
        RuntimeError("unexpected"),
    ],
    ids=["unknown-guild", "forbidden", "server-error", "unexpected"],
)
async def test_remove_departed_skips_a_person_it_cannot_check(db_path, error):
    conn = db.get_connection(db_path)
    db.upsert_birthday(conn, 333, 1, 1)  # still there, so this is the right server
    conn.close()
    guild = FakeGuild(cached=[333], lookups={111: error, 222: unknown_member()})
    logger = ListLogger()

    assert await remove_departed(bot_with(guild), db_path, logger) is False
    assert stored_ids(db_path) == [111, 333]
    assert len(logger.errors) == 1 and "111" in logger.errors[0]


async def test_remove_departed_does_nothing_without_a_configured_channel(db_path):
    conn = db.get_connection(db_path)
    conn.execute("DELETE FROM config")
    conn.commit()
    conn.close()
    guild = FakeGuild(lookups={111: unknown_member(), 222: unknown_member()})

    assert await remove_departed(bot_with(guild), db_path, ListLogger()) is True
    assert stored_ids(db_path) == [111, 222]
    guild.fetch_member.assert_not_awaited()


async def test_remove_departed_does_nothing_when_the_channel_is_not_found(db_path):
    # A bot started against a different server does not see the configured channel.
    bot = SimpleNamespace(get_channel=lambda _id: None, guilds=[object()])
    logger = ListLogger()

    assert await remove_departed(bot, db_path, logger) is None
    assert stored_ids(db_path) == [111, 222]
    assert logger.warnings == [] and logger.errors == []


@pytest.mark.parametrize("failing", ["get_channel", "database"])
async def test_remove_departed_never_raises(db_path, monkeypatch, failing):
    guild = FakeGuild(lookups={111: unknown_member(), 222: unknown_member()})
    bot = bot_with(guild)
    logger = ListLogger()

    with monkeypatch.context() as patched:

        def broken(*_args):
            raise sqlite3.OperationalError("locked")

        if failing == "database":
            patched.setattr(db, "list_birthdays", broken)
        else:
            bot.get_channel = broken
        assert await remove_departed(bot, db_path, logger) is False

    assert stored_ids(db_path) == [111, 222]
    assert len(logger.errors) == 1


async def test_remove_departed_holds_no_connection_while_asking_discord(db_path, opened):
    guild = FakeGuild(cached=[222])
    open_during_lookup = []

    async def fetch(user_id):
        open_during_lookup.extend(c for c in opened if not is_closed(c))
        # Someone sets a birthday while the check is waiting for Discord.
        conn = db.get_connection(db_path)
        db.upsert_birthday(conn, 333, 1, 1)
        conn.close()
        raise unknown_member()

    guild.fetch_member = fetch

    await remove_departed(bot_with(guild), db_path, ListLogger())

    assert open_during_lookup == []
    assert all(is_closed(connection) for connection in opened)
    assert stored_ids(db_path) == [222, 333]


@pytest.mark.parametrize("guild_count", [0, 2])
async def test_remove_departed_does_nothing_unless_in_exactly_one_server(db_path, guild_count):
    guild = FakeGuild(lookups={111: unknown_member()})
    bot = bot_with(guild)
    bot.guilds = [guild] * guild_count
    logger = ListLogger()

    assert await remove_departed(bot, db_path, logger) is True
    assert stored_ids(db_path) == [111, 222]
    assert len(logger.warnings) == 1
    guild.fetch_member.assert_not_awaited()


async def test_remove_departed_keeps_everyone_when_everyone_looks_departed(db_path):
    guild = FakeGuild(lookups={111: unknown_member(), 222: unknown_member()})
    logger = ListLogger()

    assert await remove_departed(bot_with(guild), db_path, logger) is True
    assert stored_ids(db_path) == [111, 222]
    assert len(logger.warnings) == 1


async def test_remove_departed_deletes_nothing_when_nobody_is_confirmed_present(db_path):
    guild = FakeGuild(lookups={111: unknown_member(), 222: OSError("network down")})

    assert await remove_departed(bot_with(guild), db_path, ListLogger()) is False
    assert stored_ids(db_path) == [111, 222]


async def test_remove_departed_can_remove_the_only_stored_person(db_path):
    conn = db.get_connection(db_path)
    db.delete_birthday(conn, 222)
    conn.close()
    guild = FakeGuild(lookups={111: unknown_member()})

    assert await remove_departed(bot_with(guild), db_path, ListLogger()) is True
    assert stored_ids(db_path) == []
