from datetime import date, datetime
from unittest.mock import AsyncMock, Mock

import pytest

from bot import db, skip_missed
from bot.scheduler import DeliveryState, run_tick

TODAY = date(2026, 12, 23)


def _at(hour, minute=0):
    return datetime(2026, 12, 23, hour, minute)


def test_after_todays_announcement_time_today_counts_as_done(conn):
    db.set_last_checked_date(conn, date(2026, 12, 1))

    assert skip_missed.skip_missed(conn, _at(9), 9, 0) == TODAY
    assert db.get_last_checked_date(conn) == TODAY


def test_before_todays_announcement_time_today_is_still_announced(conn):
    db.set_last_checked_date(conn, date(2026, 12, 1))

    assert skip_missed.skip_missed(conn, _at(8, 59), 9, 0) == date(2026, 12, 22)
    assert db.get_last_checked_date(conn) == date(2026, 12, 22)


def test_uses_the_time_an_admin_set(conn):
    db.set_config_value(conn, "announce_hour", "18")
    db.set_config_value(conn, "announce_minute", "30")

    assert skip_missed.skip_missed(conn, _at(12), 9, 0) == date(2026, 12, 22)


def test_never_moves_the_date_back(conn):
    db.set_last_checked_date(conn, TODAY)

    assert skip_missed.skip_missed(conn, _at(8), 9, 0) == TODAY
    assert db.get_last_checked_date(conn) == TODAY


@pytest.mark.parametrize("skip, expected_posts", [(False, 1), (True, 0)])
async def test_restored_backup_does_not_repeat_old_birthdays(tmp_path, skip, expected_posts):
    path = str(tmp_path / "bot.db")
    conn = db.get_connection(path)
    db.upsert_birthday(conn, 111, 12, 10)
    db.set_config_value(conn, "announcement_channel_id", "5")
    db.set_last_checked_date(conn, date(2026, 12, 1))
    if skip:
        skip_missed.skip_missed(conn, _at(10), 9, 0)
    conn.close()
    poster = Mock(send=AsyncMock())

    await run_tick(path, poster, _at(10), 9, 0, Mock(), DeliveryState())

    assert poster.send.await_count == expected_posts


def test_run_updates_the_configured_database(tmp_path, monkeypatch, capsys):
    path = str(tmp_path / "bot.db")
    conn = db.get_connection(path)
    db.set_last_checked_date(conn, date(2026, 12, 1))
    conn.close()
    monkeypatch.setattr("dotenv.load_dotenv", Mock())
    monkeypatch.setenv("DISCORD_BOT_TOKEN", "abc123")
    monkeypatch.setenv("DB_PATH", path)
    monkeypatch.setenv("TZ", "UTC")
    monkeypatch.delenv("GUILD_ID", raising=False)

    skip_missed.run()

    conn = db.get_connection(path)
    saved = db.get_last_checked_date(conn)
    conn.close()
    assert saved > date(2026, 12, 1)
    assert str(saved) in capsys.readouterr().out


def test_run_refuses_when_there_is_no_database(tmp_path, monkeypatch):
    path = tmp_path / "missing.db"
    monkeypatch.setattr("dotenv.load_dotenv", Mock())
    monkeypatch.setenv("DISCORD_BOT_TOKEN", "abc123")
    monkeypatch.setenv("DB_PATH", str(path))
    monkeypatch.delenv("GUILD_ID", raising=False)

    with pytest.raises(SystemExit, match="No database"):
        skip_missed.run()

    assert not path.exists()
