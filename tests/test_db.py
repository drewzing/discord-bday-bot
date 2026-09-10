from datetime import date

import pytest

from bot import db


def test_upsert_and_get_birthday(conn):
    db.upsert_birthday(conn, user_id=111, month=8, day=25)

    assert db.get_birthday(conn, 111) == (8, 25)


def test_upsert_overwrites_existing(conn):
    db.upsert_birthday(conn, user_id=111, month=8, day=25)
    db.upsert_birthday(conn, user_id=111, month=12, day=3)

    assert db.get_birthday(conn, 111) == (12, 3)


def test_get_birthday_missing_returns_none(conn):
    assert db.get_birthday(conn, 999) is None


def test_delete_birthday_removes_row_and_returns_true(conn):
    db.upsert_birthday(conn, user_id=111, month=8, day=25)

    deleted = db.delete_birthday(conn, 111)

    assert deleted is True
    assert db.get_birthday(conn, 111) is None


def test_delete_birthday_missing_returns_false(conn):
    assert db.delete_birthday(conn, 999) is False


def test_list_birthdays_returns_all_rows(conn):
    db.upsert_birthday(conn, user_id=111, month=8, day=25)
    db.upsert_birthday(conn, user_id=222, month=12, day=3)

    rows = db.list_birthdays(conn)

    assert sorted(rows) == [(111, 8, 25), (222, 12, 3)]


def test_config_value_roundtrip(conn):
    assert db.get_config_value(conn, "message_template") is None

    db.set_config_value(conn, "message_template", "Hi {name}!")

    assert db.get_config_value(conn, "message_template") == "Hi {name}!"


def test_set_config_value_overwrites(conn):
    db.set_config_value(conn, "announcement_channel_id", "111")
    db.set_config_value(conn, "announcement_channel_id", "222")

    assert db.get_config_value(conn, "announcement_channel_id") == "222"


def test_last_checked_date_roundtrip(conn):
    assert db.get_last_checked_date(conn) is None

    db.set_last_checked_date(conn, date(2026, 8, 25))

    assert db.get_last_checked_date(conn) == date(2026, 8, 25)


def test_init_db_is_idempotent(conn):
    db.init_db(conn)
    db.init_db(conn)


def test_get_connection_creates_missing_parent_directory(tmp_path):
    db_path = tmp_path / "nested" / "does" / "not" / "exist" / "discord-bday-bot.db"

    conn = db.get_connection(str(db_path))
    conn.close()

    assert db_path.exists()
