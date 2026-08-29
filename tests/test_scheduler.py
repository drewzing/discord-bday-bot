from datetime import date, datetime
from unittest.mock import AsyncMock
from zoneinfo import ZoneInfo

import pytest

from bot import db
from bot.scheduler import (
    build_catchup_message,
    build_todays_message,
    perform_daily_check,
    perform_startup_catchup,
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

    async def _record(self, channel_id, content):
        self.sent.append((channel_id, content))


class ListLogger:
    def __init__(self):
        self.warnings = []

    def warning(self, msg, *args):
        self.warnings.append(msg % args if args else msg)

    def info(self, msg, *args):
        pass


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
async def test_perform_startup_catchup_posts_and_advances_last_checked(conn):
    db.set_config_value(conn, "announcement_channel_id", "555")
    db.set_last_checked_date(conn, date(2026, 8, 20))
    db.upsert_birthday(conn, 222, 8, 22)
    poster = RecordingPoster()

    await perform_startup_catchup(conn, poster, date(2026, 8, 25), ListLogger())

    assert len(poster.sent) == 1
    channel_id, content = poster.sent[0]
    assert channel_id == 555
    assert "<@222>" in content
    assert db.get_last_checked_date(conn) == date(2026, 8, 24)


@pytest.mark.asyncio
async def test_perform_startup_catchup_noop_when_nothing_missed(conn):
    db.set_last_checked_date(conn, date(2026, 8, 24))
    poster = RecordingPoster()

    await perform_startup_catchup(conn, poster, date(2026, 8, 25), ListLogger())

    assert poster.sent == []
    assert db.get_last_checked_date(conn) == date(2026, 8, 24)


@pytest.mark.asyncio
async def test_perform_startup_catchup_logs_warning_when_no_channel(conn):
    db.set_last_checked_date(conn, date(2026, 8, 20))
    db.upsert_birthday(conn, 222, 8, 22)
    poster = RecordingPoster()
    logger = ListLogger()

    await perform_startup_catchup(conn, poster, date(2026, 8, 25), logger)

    assert poster.sent == []
    assert len(logger.warnings) == 1
    assert db.get_last_checked_date(conn) == date(2026, 8, 24)


@pytest.mark.asyncio
async def test_perform_daily_check_skips_before_scheduled_time(conn):
    poster = RecordingPoster()
    now = datetime(2026, 8, 25, 8, 59, tzinfo=ZoneInfo("UTC"))

    await perform_daily_check(conn, poster, now, announce_hour=9, announce_minute=0, logger=ListLogger())

    assert poster.sent == []
    assert db.get_last_checked_date(conn) is None


@pytest.mark.asyncio
async def test_perform_daily_check_posts_at_scheduled_time(conn):
    db.set_config_value(conn, "announcement_channel_id", "555")
    db.upsert_birthday(conn, 111, 8, 25)
    poster = RecordingPoster()
    now = datetime(2026, 8, 25, 9, 0, tzinfo=ZoneInfo("UTC"))

    await perform_daily_check(conn, poster, now, announce_hour=9, announce_minute=0, logger=ListLogger())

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

    await perform_daily_check(conn, poster, now, announce_hour=9, announce_minute=0, logger=ListLogger())

    assert poster.sent == []


@pytest.mark.asyncio
async def test_perform_daily_check_no_channel_skips_but_advances_date(conn):
    db.upsert_birthday(conn, 111, 8, 25)
    poster = RecordingPoster()
    logger = ListLogger()
    now = datetime(2026, 8, 25, 9, 0, tzinfo=ZoneInfo("UTC"))

    await perform_daily_check(conn, poster, now, announce_hour=9, announce_minute=0, logger=logger)

    assert poster.sent == []
    assert len(logger.warnings) == 1
    assert db.get_last_checked_date(conn) == date(2026, 8, 25)


@pytest.mark.asyncio
async def test_perform_daily_check_no_birthdays_still_advances_date(conn):
    poster = RecordingPoster()
    now = datetime(2026, 8, 25, 9, 0, tzinfo=ZoneInfo("UTC"))

    await perform_daily_check(conn, poster, now, announce_hour=9, announce_minute=0, logger=ListLogger())

    assert poster.sent == []
    assert db.get_last_checked_date(conn) == date(2026, 8, 25)


@pytest.mark.asyncio
async def test_perform_daily_check_uses_db_configured_time_over_default(conn):
    db.set_config_value(conn, "announcement_channel_id", "555")
    db.set_config_value(conn, "announce_hour", "14")
    db.set_config_value(conn, "announce_minute", "30")
    db.upsert_birthday(conn, 111, 8, 25)
    poster = RecordingPoster()
    now = datetime(2026, 8, 25, 14, 30, tzinfo=ZoneInfo("UTC"))

    await perform_daily_check(conn, poster, now, announce_hour=9, announce_minute=0, logger=ListLogger())

    assert len(poster.sent) == 1


@pytest.mark.asyncio
async def test_perform_daily_check_db_configured_time_not_yet_reached_skips(conn):
    db.set_config_value(conn, "announcement_channel_id", "555")
    db.set_config_value(conn, "announce_hour", "14")
    db.set_config_value(conn, "announce_minute", "30")
    db.upsert_birthday(conn, 111, 8, 25)
    poster = RecordingPoster()
    now = datetime(2026, 8, 25, 9, 0, tzinfo=ZoneInfo("UTC"))

    await perform_daily_check(conn, poster, now, announce_hour=9, announce_minute=0, logger=ListLogger())

    assert poster.sent == []
    assert db.get_last_checked_date(conn) is None
