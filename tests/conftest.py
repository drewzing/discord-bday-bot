import sqlite3

import pytest

from bot import db
from bot.db import init_db


@pytest.fixture
def conn():
    connection = sqlite3.connect(":memory:")
    init_db(connection)
    yield connection
    connection.close()


@pytest.fixture
def opened(monkeypatch):
    """Every connection opened through db.get_connection during the test."""
    connections = []
    real = db.get_connection

    def recording(path):
        connections.append(real(path))
        return connections[-1]

    monkeypatch.setattr(db, "get_connection", recording)
    return connections


def is_closed(connection) -> bool:
    try:
        connection.execute("SELECT 1")
    except sqlite3.ProgrammingError:
        return True
    return False
