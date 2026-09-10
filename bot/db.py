import os
import sqlite3
from datetime import date

_SCHEMA = """
CREATE TABLE IF NOT EXISTS birthdays (
    user_id INTEGER PRIMARY KEY,
    month INTEGER NOT NULL,
    day INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS config (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
"""


def get_connection(db_path: str) -> sqlite3.Connection:
    parent_dir = os.path.dirname(db_path)
    if parent_dir:
        os.makedirs(parent_dir, exist_ok=True)
    conn = sqlite3.connect(db_path)
    init_db(conn)
    return conn


def init_db(conn: sqlite3.Connection) -> None:
    conn.executescript(_SCHEMA)
    conn.commit()


def upsert_birthday(conn: sqlite3.Connection, user_id: int, month: int, day: int) -> None:
    conn.execute(
        "INSERT INTO birthdays (user_id, month, day) VALUES (?, ?, ?) "
        "ON CONFLICT(user_id) DO UPDATE SET month = excluded.month, day = excluded.day",
        (user_id, month, day),
    )
    conn.commit()


def get_birthday(conn: sqlite3.Connection, user_id: int) -> tuple[int, int] | None:
    row = conn.execute(
        "SELECT month, day FROM birthdays WHERE user_id = ?", (user_id,)
    ).fetchone()
    return tuple(row) if row else None


def delete_birthday(conn: sqlite3.Connection, user_id: int) -> bool:
    cursor = conn.execute("DELETE FROM birthdays WHERE user_id = ?", (user_id,))
    conn.commit()
    return cursor.rowcount > 0


def list_birthdays(conn: sqlite3.Connection) -> list[tuple[int, int, int]]:
    rows = conn.execute("SELECT user_id, month, day FROM birthdays").fetchall()
    return [tuple(row) for row in rows]


def get_config_value(conn: sqlite3.Connection, key: str) -> str | None:
    row = conn.execute("SELECT value FROM config WHERE key = ?", (key,)).fetchone()
    return row[0] if row else None


def set_config_value(conn: sqlite3.Connection, key: str, value: str) -> None:
    conn.execute(
        "INSERT INTO config (key, value) VALUES (?, ?) "
        "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        (key, value),
    )
    conn.commit()


def get_last_checked_date(conn: sqlite3.Connection) -> date | None:
    value = get_config_value(conn, "last_checked_date")
    return date.fromisoformat(value) if value else None


def set_last_checked_date(conn: sqlite3.Connection, value: date) -> None:
    set_config_value(conn, "last_checked_date", value.isoformat())
