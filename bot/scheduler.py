import sqlite3
from datetime import date

from bot import announce, dates, db


def build_todays_message(conn: sqlite3.Connection, today: date) -> str | None:
    birthdays = db.list_birthdays(conn)
    matches = dates.birthdays_matching_date(birthdays, today)

    if not matches:
        return None

    template = db.get_config_value(conn, "message_template") or announce.DEFAULT_TEMPLATE
    user_ids = [user_id for user_id, _month, _day in matches]
    return announce.render_announcement(template, user_ids)
