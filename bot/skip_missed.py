"""Run after restoring a backup, so the bot does not announce old birthdays again."""
import contextlib
import os
import sqlite3
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from bot import db
from bot.config import load_config
from bot.scheduler import effective_time


def skip_missed(
    conn: sqlite3.Connection, now: datetime, default_hour: int, default_minute: int
) -> date:
    """Mark every announcement that was due before `now` as done. Returns the last such day."""
    day = now.date()
    if (now.hour, now.minute) < effective_time(conn, default_hour, default_minute):
        day -= timedelta(days=1)

    last_checked = db.get_last_checked_date(conn)
    if last_checked is not None and last_checked >= day:
        return last_checked
    db.set_last_checked_date(conn, day)
    return day


def run() -> None:
    from dotenv import load_dotenv

    load_dotenv()
    config = load_config()
    if not os.path.exists(config.db_path):
        raise SystemExit(f"No database at {config.db_path}")
    now = datetime.now(ZoneInfo(config.timezone))
    with contextlib.closing(db.get_connection(config.db_path)) as conn:
        day = skip_missed(conn, now, config.announce_hour, config.announce_minute)
    print(f"Birthdays up to {day} will not be announced again.")


if __name__ == "__main__":
    run()
