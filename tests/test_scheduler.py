import asyncio
import logging
import sqlite3
from datetime import date, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock
from zoneinfo import ZoneInfo

import discord
import pytest

from bot import db
from bot.config import Config
from tests.conftest import is_closed
from bot.scheduler import (
    ChannelNotFoundError,
    DeliveryState,
    DiscordPoster,
    build_catchup_message,
    build_todays_message,
    effective_time,
    perform_catchup,
    perform_daily_check,
    run_tick,
    start_loop,
)


def test_build_todays_message_returns_none_when_no_match(conn):
    db.upsert_birthday(conn, 111, 12, 3)

    result = build_todays_message(conn, date(2026, 8, 25))

    assert result is None


def test_build_todays_message_uses_default_template(conn):
    db.upsert_birthday(conn, 111, 8, 25)

    result = build_todays_message(conn, date(2026, 8, 25))

    assert result == "🎉 Happy Birthday <@111>! 🎉"


def test_build_todays_message_uses_custom_template(conn):
    db.upsert_birthday(conn, 111, 8, 25)
    db.set_config_value(conn, "message_template", "Yo {name}, happy bday!")

    result = build_todays_message(conn, date(2026, 8, 25))

    assert result == "Yo <@111>, happy bday!"


def test_build_todays_message_combines_same_day_birthdays(conn):
    db.upsert_birthday(conn, 111, 8, 25)
    db.upsert_birthday(conn, 222, 8, 25)

    result = build_todays_message(conn, date(2026, 8, 25))

    assert result == "🎉 Happy Birthday <@111> and <@222>! 🎉"


class RecordingPoster:
    def __init__(self):
        self.sent: list[tuple[int, str]] = []
        self.send = AsyncMock(side_effect=self._record)

    async def _record(self, channel_id, content, nonce=None):
        self.sent.append((channel_id, content))


class ListLogger:
    def __init__(self):
        self.warnings = []
        self.errors = []
        self.infos = []

    def warning(self, msg, *args):
        self.warnings.append(msg % args if args else msg)

    def info(self, msg, *args):
        self.infos.append(msg % args if args else msg)

    def exception(self, msg, *args):
        self.errors.append(msg % args if args else msg)


def test_build_catchup_message_none_when_no_gap(conn):
    db.set_last_checked_date(conn, date(2026, 8, 24))

    assert build_catchup_message(conn, date(2026, 8, 25)) is None


def test_build_catchup_message_none_when_gap_has_no_birthdays(conn):
    db.set_last_checked_date(conn, date(2026, 8, 20))
    db.upsert_birthday(conn, 111, 12, 3)

    assert build_catchup_message(conn, date(2026, 8, 25)) is None


def test_build_catchup_message_covers_missed_birthdays(conn):
    db.set_last_checked_date(conn, date(2026, 8, 24))
    db.upsert_birthday(conn, 111, 8, 25)  # today itself: not part of the gap
    db.set_last_checked_date(conn, date(2026, 8, 20))
    db.upsert_birthday(conn, 222, 8, 22)

    result = build_catchup_message(conn, date(2026, 8, 25))

    assert "<@222>" in result
    assert "Aug 22" in result
    assert "<@111>" not in result  # today is handled by the normal check, not catch-up


@pytest.mark.asyncio
async def test_perform_catchup_posts_and_advances_last_checked(conn):
    db.set_config_value(conn, "announcement_channel_id", "555")
    db.set_last_checked_date(conn, date(2026, 8, 20))
    db.upsert_birthday(conn, 222, 8, 22)
    poster = RecordingPoster()

    await perform_catchup(conn, poster, date(2026, 8, 25), ListLogger(), DeliveryState())

    assert len(poster.sent) == 1
    channel_id, content = poster.sent[0]
    assert channel_id == 555
    assert "<@222>" in content
    assert db.get_last_checked_date(conn) == date(2026, 8, 24)


@pytest.mark.asyncio
async def test_perform_catchup_noop_when_nothing_missed(conn):
    db.set_last_checked_date(conn, date(2026, 8, 24))
    poster = RecordingPoster()

    await perform_catchup(conn, poster, date(2026, 8, 25), ListLogger(), DeliveryState())

    assert poster.sent == []
    assert db.get_last_checked_date(conn) == date(2026, 8, 24)


@pytest.mark.asyncio
async def test_perform_catchup_logs_warning_when_no_channel(conn):
    db.set_last_checked_date(conn, date(2026, 8, 20))
    db.upsert_birthday(conn, 222, 8, 22)
    poster = RecordingPoster()
    logger = ListLogger()

    await perform_catchup(conn, poster, date(2026, 8, 25), logger, DeliveryState())

    assert poster.sent == []
    assert len(logger.warnings) == 1
    assert db.get_last_checked_date(conn) == date(2026, 8, 24)


@pytest.mark.asyncio
async def test_perform_daily_check_skips_before_scheduled_time(conn):
    poster = RecordingPoster()
    now = datetime(2026, 8, 25, 8, 59, tzinfo=ZoneInfo("UTC"))

    await perform_daily_check(conn, poster, now, announce_hour=9, announce_minute=0, logger=ListLogger(), state=DeliveryState())

    assert poster.sent == []
    assert db.get_last_checked_date(conn) is None


@pytest.mark.asyncio
async def test_perform_daily_check_posts_at_scheduled_time(conn):
    db.set_config_value(conn, "announcement_channel_id", "555")
    db.upsert_birthday(conn, 111, 8, 25)
    poster = RecordingPoster()
    now = datetime(2026, 8, 25, 9, 0, tzinfo=ZoneInfo("UTC"))

    await perform_daily_check(conn, poster, now, announce_hour=9, announce_minute=0, logger=ListLogger(), state=DeliveryState())

    assert len(poster.sent) == 1
    channel_id, content = poster.sent[0]
    assert channel_id == 555
    assert content == "@everyone 🎉 Happy Birthday <@111>! 🎉"
    assert db.get_last_checked_date(conn) == date(2026, 8, 25)


@pytest.mark.asyncio
async def test_perform_daily_check_is_idempotent_for_same_day(conn):
    db.set_config_value(conn, "announcement_channel_id", "555")
    db.upsert_birthday(conn, 111, 8, 25)
    db.set_last_checked_date(conn, date(2026, 8, 25))
    poster = RecordingPoster()
    now = datetime(2026, 8, 25, 9, 30, tzinfo=ZoneInfo("UTC"))

    await perform_daily_check(conn, poster, now, announce_hour=9, announce_minute=0, logger=ListLogger(), state=DeliveryState())

    assert poster.sent == []


@pytest.mark.asyncio
async def test_perform_daily_check_no_channel_skips_but_advances_date(conn):
    db.upsert_birthday(conn, 111, 8, 25)
    poster = RecordingPoster()
    logger = ListLogger()
    now = datetime(2026, 8, 25, 9, 0, tzinfo=ZoneInfo("UTC"))

    await perform_daily_check(conn, poster, now, announce_hour=9, announce_minute=0, logger=logger, state=DeliveryState())

    assert poster.sent == []
    assert len(logger.warnings) == 1
    assert db.get_last_checked_date(conn) == date(2026, 8, 25)


@pytest.mark.asyncio
async def test_perform_daily_check_no_birthdays_still_advances_date(conn):
    poster = RecordingPoster()
    logger = ListLogger()
    now = datetime(2026, 8, 25, 9, 0, tzinfo=ZoneInfo("UTC"))

    await perform_daily_check(conn, poster, now, announce_hour=9, announce_minute=0, logger=logger, state=DeliveryState())

    assert poster.sent == []
    assert db.get_last_checked_date(conn) == date(2026, 8, 25)
    assert logger.infos == ["Checked 2026-08-25: no birthdays today"]


@pytest.mark.asyncio
async def test_perform_daily_check_uses_db_configured_time_over_default(conn):
    db.set_config_value(conn, "announcement_channel_id", "555")
    db.set_config_value(conn, "announce_hour", "14")
    db.set_config_value(conn, "announce_minute", "30")
    db.upsert_birthday(conn, 111, 8, 25)
    poster = RecordingPoster()
    now = datetime(2026, 8, 25, 14, 30, tzinfo=ZoneInfo("UTC"))

    await perform_daily_check(conn, poster, now, announce_hour=9, announce_minute=0, logger=ListLogger(), state=DeliveryState())

    assert len(poster.sent) == 1


@pytest.mark.asyncio
async def test_perform_daily_check_db_configured_time_not_yet_reached_skips(conn):
    db.set_config_value(conn, "announcement_channel_id", "555")
    db.set_config_value(conn, "announce_hour", "14")
    db.set_config_value(conn, "announce_minute", "30")
    db.upsert_birthday(conn, 111, 8, 25)
    poster = RecordingPoster()
    now = datetime(2026, 8, 25, 9, 0, tzinfo=ZoneInfo("UTC"))

    await perform_daily_check(conn, poster, now, announce_hour=9, announce_minute=0, logger=ListLogger(), state=DeliveryState())

    assert poster.sent == []
    assert db.get_last_checked_date(conn) is None


UTC = ZoneInfo("UTC")
NINE_AM = datetime(2026, 8, 25, 9, 0, tzinfo=UTC)


def http_error(cls, status):
    return cls(SimpleNamespace(status=status, reason="test"), "test")


class FlakyPoster:
    """Raises the queued errors in order, then succeeds. Records every attempt."""

    def __init__(self, *errors):
        self.errors = list(errors)
        self.attempts: list[str] = []  # nonce of every call
        self.sent: list[str] = []  # content of successful calls

    async def send(self, channel_id, content, nonce=None):
        self.attempts.append(nonce)
        if self.errors:
            raise self.errors.pop(0)
        self.sent.append(content)


@pytest.fixture
def db_path(tmp_path):
    """Channel set, 111 has a birthday on Aug 25, and Aug 24 was checked."""
    path = str(tmp_path / "bot.db")
    conn = db.get_connection(path)
    db.set_config_value(conn, "announcement_channel_id", "555")
    db.upsert_birthday(conn, 111, 8, 25)
    db.set_last_checked_date(conn, date(2026, 8, 24))
    conn.close()
    return path


def last_checked(path):
    conn = db.get_connection(path)
    try:
        return db.get_last_checked_date(conn)
    finally:
        conn.close()


async def tick(path, poster, now, state, logger=None):
    await run_tick(path, poster, now, 9, 0, logger or ListLogger(), state)


@pytest.mark.parametrize(
    "error",
    [
        http_error(discord.Forbidden, 403),
        http_error(discord.DiscordServerError, 503),
        OSError("network down"),
    ],
)
async def test_run_tick_retries_failed_daily_post_once(db_path, error):
    poster, state, logger = FlakyPoster(error), DeliveryState(), ListLogger()

    await tick(db_path, poster, NINE_AM, state, logger)
    assert poster.sent == []
    assert len(logger.errors) == 1
    assert last_checked(db_path) == date(2026, 8, 24)

    await tick(db_path, poster, NINE_AM + timedelta(minutes=1), state)
    await tick(db_path, poster, NINE_AM + timedelta(minutes=2), state)

    assert poster.sent == ["@everyone 🎉 Happy Birthday <@111>! 🎉"]
    assert poster.attempts == ["daily-2026-08-25"] * 2
    assert last_checked(db_path) == date(2026, 8, 25)
    assert state.failures == 0


async def test_run_tick_does_not_repost_when_marker_write_fails(db_path, monkeypatch):
    conn = db.get_connection(db_path)
    db.upsert_birthday(conn, 222, 8, 22)
    db.set_last_checked_date(conn, date(2026, 8, 20))
    conn.close()
    poster, state = FlakyPoster(), DeliveryState()

    with monkeypatch.context() as patched:

        def broken(*_args):
            raise sqlite3.OperationalError("disk full")

        patched.setattr(db, "set_last_checked_date", broken)
        await tick(db_path, poster, NINE_AM, state)
        await tick(db_path, poster, NINE_AM + timedelta(minutes=1), state)
    await tick(db_path, poster, NINE_AM + timedelta(minutes=2), state)

    assert poster.attempts == ["catchup-2026-08-25", "daily-2026-08-25"]
    assert last_checked(db_path) == date(2026, 8, 25)
    assert state.unsaved_marker is None


async def test_run_tick_unsaved_post_is_not_repeated_after_midnight(db_path, monkeypatch):
    poster, state = FlakyPoster(), DeliveryState()

    with monkeypatch.context() as patched:

        def broken(*_args):
            raise sqlite3.OperationalError("disk full")

        patched.setattr(db, "set_last_checked_date", broken)
        await tick(db_path, poster, NINE_AM, state)
        await tick(db_path, poster, datetime(2026, 8, 26, 0, 0, tzinfo=UTC), state)
    await tick(db_path, poster, datetime(2026, 8, 26, 0, 1, tzinfo=UTC), state)

    assert poster.attempts == ["daily-2026-08-25"]
    assert last_checked(db_path) == date(2026, 8, 25)


async def test_run_tick_failed_first_post_on_a_fresh_install_becomes_catchup(db_path):
    conn = db.get_connection(db_path)
    conn.execute("DELETE FROM config WHERE key = 'last_checked_date'")
    conn.commit()
    conn.close()
    poster, state = FlakyPoster(http_error(discord.Forbidden, 403)), DeliveryState()

    await tick(db_path, poster, NINE_AM, state)
    await tick(db_path, poster, datetime(2026, 8, 26, 0, 0, tzinfo=UTC), state)

    assert len(poster.sent) == 1
    assert "<@111> (Aug 25)" in poster.sent[0]


async def test_run_tick_failed_catchup_is_retried_before_todays_post(db_path):
    conn = db.get_connection(db_path)
    db.upsert_birthday(conn, 222, 8, 22)
    db.set_last_checked_date(conn, date(2026, 8, 20))
    conn.close()
    poster, state = FlakyPoster(http_error(discord.Forbidden, 403)), DeliveryState()

    await tick(db_path, poster, NINE_AM, state)
    assert poster.sent == []
    assert last_checked(db_path) == date(2026, 8, 20)

    await tick(db_path, poster, NINE_AM + timedelta(minutes=1), state)

    assert [("<@222> (Aug 22)" in m, "<@111>" in m) for m in poster.sent] == [
        (True, False),
        (False, True),
    ]
    assert poster.attempts == ["catchup-2026-08-25"] * 2 + ["daily-2026-08-25"]
    assert last_checked(db_path) == date(2026, 8, 25)


async def test_run_tick_slows_down_after_five_failures(db_path):
    poster = FlakyPoster(*[http_error(discord.Forbidden, 403) for _ in range(100)])
    state, logger = DeliveryState(), ListLogger()

    for minute in range(60):
        await tick(db_path, poster, NINE_AM + timedelta(minutes=minute), state, logger)

    # 09:00 to 09:04, then 09:19, 09:34 and 09:49
    assert len(poster.attempts) == 8
    assert len(logger.errors) == 8
    assert last_checked(db_path) == date(2026, 8, 24)


async def test_run_tick_post_that_failed_all_day_becomes_catchup(db_path):
    poster = FlakyPoster(http_error(discord.Forbidden, 403))
    state = DeliveryState()

    await tick(db_path, poster, NINE_AM, state)
    await tick(db_path, poster, datetime(2026, 8, 26, 0, 0, tzinfo=UTC), state)

    assert len(poster.sent) == 1
    assert "<@111> (Aug 25)" in poster.sent[0]
    assert last_checked(db_path) == date(2026, 8, 25)


@pytest.mark.parametrize("days_ago", [0, 1], ids=["daily", "catchup"])
async def test_start_loop_survives_a_failed_post(tmp_path, days_ago):
    path = str(tmp_path / "bot.db")
    today = datetime.now(UTC).date()
    birthday = today - timedelta(days=days_ago)
    conn = db.get_connection(path)
    db.set_config_value(conn, "announcement_channel_id", "555")
    db.upsert_birthday(conn, 111, birthday.month, birthday.day)
    db.set_last_checked_date(conn, birthday - timedelta(days=1))
    conn.close()
    delivered = asyncio.Event()
    outcomes = [http_error(discord.Forbidden, 403)]

    async def send(content, nonce=None):
        if outcomes:
            raise outcomes.pop()
        delivered.set()

    guild = SimpleNamespace(get_member=lambda _id: object())
    bot = SimpleNamespace(
        wait_until_ready=AsyncMock(),
        get_channel=lambda _id: SimpleNamespace(send=send, guild=guild),
        guilds=[guild],
    )

    loop = start_loop(bot, Config("token", "UTC", path, 0, 0))
    loop.change_interval(seconds=0.01)
    try:
        await asyncio.wait_for(delivered.wait(), timeout=5)
        assert loop.is_running()
    finally:
        loop.cancel()


async def test_discord_poster_raises_when_channel_is_missing():
    poster = DiscordPoster(SimpleNamespace(get_channel=lambda _id: None))

    with pytest.raises(ChannelNotFoundError, match="555"):
        await poster.send(555, "hi")


async def test_run_tick_missing_channel_is_logged_and_retried(db_path):
    channel = SimpleNamespace(send=AsyncMock())
    channels = {}
    poster = DiscordPoster(SimpleNamespace(get_channel=channels.get))
    state, logger = DeliveryState(), ListLogger()

    await tick(db_path, poster, NINE_AM, state, logger)
    assert len(logger.errors) == 1
    assert last_checked(db_path) == date(2026, 8, 24)

    channels[555] = channel
    await tick(db_path, poster, NINE_AM + timedelta(minutes=1), state)

    channel.send.assert_awaited_once_with(
        "@everyone 🎉 Happy Birthday <@111>! 🎉", nonce="daily-2026-08-25"
    )
    assert last_checked(db_path) == date(2026, 8, 25)


def test_discord_py_enforces_nonces():
    with discord.http.handle_message_parameters(content="hi", nonce="n") as params:
        assert params.payload["enforce_nonce"] is True


async def test_perform_catchup_warning_counts_every_missed_birthday(conn):
    db.set_last_checked_date(conn, date(2026, 8, 20))
    for user_id, day in [(111, 21), (222, 22), (333, 22)]:
        db.upsert_birthday(conn, user_id, 8, day)
    logger = ListLogger()

    await perform_catchup(conn, FlakyPoster(), date(2026, 8, 25), logger, DeliveryState())

    assert "3 missed birthday(s)" in logger.warnings[0]


def test_effective_time_prefers_stored_settings_over_defaults(conn):
    assert effective_time(conn, 9, 30) == (9, 30)

    db.set_config_value(conn, "announce_hour", "14")
    db.set_config_value(conn, "announce_minute", "0")

    assert effective_time(conn, 9, 30) == (14, 0)


async def test_start_loop_removes_departed_people_before_announcing_them(tmp_path):
    path = str(tmp_path / "bot.db")
    today = datetime.now(UTC).date()
    yesterday = today - timedelta(days=1)
    conn = db.get_connection(path)
    db.set_config_value(conn, "announcement_channel_id", "555")
    db.upsert_birthday(conn, 111, yesterday.month, yesterday.day)  # left while offline
    db.upsert_birthday(conn, 222, today.month, today.day)
    db.set_last_checked_date(conn, today - timedelta(days=2))
    conn.close()
    delivered = asyncio.Event()
    sent = []

    async def send(content, nonce=None):
        sent.append(content)
        delivered.set()

    async def fetch_member(_user_id):
        raise discord.NotFound(
            SimpleNamespace(status=404, reason="test"), {"code": 10007, "message": "test"}
        )

    guild = SimpleNamespace(
        get_member=lambda user_id: object() if user_id == 222 else None,
        fetch_member=fetch_member,
    )
    bot = SimpleNamespace(
        wait_until_ready=AsyncMock(),
        get_channel=lambda _id: SimpleNamespace(send=send, guild=guild),
        guilds=[guild],
    )

    loop = start_loop(bot, Config("token", "UTC", path, 0, 0))
    try:
        await asyncio.wait_for(delivered.wait(), timeout=5)
    finally:
        loop.cancel()

    assert sent == ["@everyone 🎉 Happy Birthday <@222>! 🎉"]


async def test_start_loop_cleans_up_once_per_local_day_before_the_check(monkeypatch):
    class Clock(datetime):
        current = datetime(2026, 8, 25, 23, 58, tzinfo=UTC)

        @classmethod
        def now(cls, tz=None):
            return cls.current

    events = []
    ticks = asyncio.Queue()

    async def cleanup(*_args):
        events.append(("cleanup", Clock.current.day))
        return True

    async def check(*_args):
        events.append(("check", Clock.current.day))
        ticks.put_nowait(None)
        if sum(name == "check" for name, _day in events) == 2:
            Clock.current = datetime(2026, 8, 26, 0, 0, tzinfo=UTC)

    monkeypatch.setattr("bot.scheduler.datetime", Clock)
    monkeypatch.setattr("bot.members.remove_departed", cleanup)
    monkeypatch.setattr("bot.scheduler.run_tick", check)
    bot = SimpleNamespace(wait_until_ready=AsyncMock())

    loop = start_loop(bot, Config("token", "UTC", ":memory:", 9, 0))
    loop.change_interval(seconds=0.01)
    try:
        for _ in range(4):
            await asyncio.wait_for(ticks.get(), timeout=5)
    finally:
        loop.cancel()

    assert events[:6] == [
        ("cleanup", 25), ("check", 25), ("check", 25),
        ("cleanup", 26), ("check", 26), ("check", 26),
    ]


async def test_start_loop_logs_ready_only_after_discord_is_connected(monkeypatch, caplog):
    caplog.set_level(logging.INFO, logger="discord_bday_bot")
    ready = "Ready: connected to Discord, birthday checks are running"
    connected, ticked = asyncio.Event(), asyncio.Event()

    async def check(*_args):
        ticked.set()

    monkeypatch.setattr("bot.members.remove_departed", AsyncMock())
    monkeypatch.setattr("bot.scheduler.run_tick", check)
    bot = SimpleNamespace(wait_until_ready=connected.wait)

    loop = start_loop(bot, Config("token", "UTC", ":memory:", 9, 0))
    try:
        await asyncio.sleep(0.05)
        assert ready not in caplog.messages

        connected.set()
        await asyncio.wait_for(ticked.wait(), timeout=5)
        assert ready in caplog.messages
    finally:
        loop.cancel()


@pytest.mark.parametrize(
    "result, cleanup_minutes",
    [
        (True, [0]),
        (None, list(range(40))),  # channel not cached: no API call, so every tick
        (False, [0, 15, 30]),
    ],
    ids=["done", "channel-not-ready", "failed"],
)
async def test_start_loop_retries_an_unfinished_cleanup(monkeypatch, result, cleanup_minutes):
    start = datetime(2026, 8, 25, 10, 0, tzinfo=UTC)

    class Clock(datetime):
        current = start

        @classmethod
        def now(cls, tz=None):
            return cls.current

    cleanups = []
    done = asyncio.Event()

    async def cleanup(*_args):
        cleanups.append((Clock.current - start) // timedelta(minutes=1))
        return result

    async def check(*_args):
        Clock.current += timedelta(minutes=1)
        if Clock.current >= start + timedelta(minutes=40):
            done.set()
            await asyncio.Event().wait()  # hold the loop here

    monkeypatch.setattr("bot.scheduler.datetime", Clock)
    monkeypatch.setattr("bot.members.remove_departed", cleanup)
    monkeypatch.setattr("bot.scheduler.run_tick", check)

    loop = start_loop(SimpleNamespace(wait_until_ready=AsyncMock()), Config("t", "UTC", ":memory:", 9, 0))
    loop.change_interval(seconds=0.001)
    try:
        await asyncio.wait_for(done.wait(), timeout=10)
    finally:
        loop.cancel()

    assert cleanups == cleanup_minutes


async def test_start_loop_posts_at_the_configured_time_in_the_configured_timezone(tmp_path, monkeypatch):
    # 14:30 in New York on Aug 25 is 18:30 UTC.
    class Clock(datetime):
        current = datetime(2026, 8, 25, 18, 29, tzinfo=UTC)

        @classmethod
        def now(cls, tz=None):
            return cls.current.astimezone(tz)

    path = str(tmp_path / "bot.db")
    conn = db.get_connection(path)
    db.set_config_value(conn, "announcement_channel_id", "555")
    db.upsert_birthday(conn, 111, 8, 25)
    db.set_last_checked_date(conn, date(2026, 8, 24))
    conn.close()
    ticks = asyncio.Queue()
    real_run_tick = run_tick

    async def observed(*args):
        await real_run_tick(*args)
        ticks.put_nowait(None)

    monkeypatch.setattr("bot.scheduler.datetime", Clock)
    monkeypatch.setattr("bot.scheduler.run_tick", observed)
    monkeypatch.setattr("bot.members.remove_departed", AsyncMock(return_value=True))
    channel = SimpleNamespace(send=AsyncMock())
    bot = SimpleNamespace(wait_until_ready=AsyncMock(), get_channel=lambda _id: channel)

    loop = start_loop(bot, Config("t", "America/New_York", path, 14, 30))
    loop.change_interval(seconds=0.01)
    try:
        for _ in range(3):
            await asyncio.wait_for(ticks.get(), timeout=5)
        channel.send.assert_not_awaited()  # 14:29

        Clock.current = datetime(2026, 8, 25, 18, 30, tzinfo=UTC)
        for _ in range(3):
            await asyncio.wait_for(ticks.get(), timeout=5)
        channel.send.assert_awaited_once()
    finally:
        loop.cancel()


@pytest.mark.parametrize("errors", [(), (OSError("network down"),)], ids=["success", "failure"])
async def test_run_tick_closes_its_connection(db_path, opened, errors):
    await tick(db_path, FlakyPoster(*errors), NINE_AM, DeliveryState())

    assert [is_closed(connection) for connection in opened] == [True]
