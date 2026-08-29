from datetime import date

from bot import db
from bot.scheduler import build_todays_message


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
