import sqlite3

from contextlib import contextmanager
from typing import Iterator

from config.settings import settings


def get_connection() -> sqlite3.Connection:
    database_path = settings.database_file

    database_path.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    connection = sqlite3.connect(
        database_path,
        timeout=30,
    )

    connection.row_factory = sqlite3.Row

    connection.execute("PRAGMA foreign_keys = ON")
    connection.execute("PRAGMA journal_mode = WAL")
    connection.execute("PRAGMA synchronous = NORMAL")
    connection.execute("PRAGMA busy_timeout = 30000")

    return connection


@contextmanager
def database_session() -> Iterator[sqlite3.Connection]:
    connection = get_connection()

    try:
        yield connection
        connection.commit()

    except Exception:
        connection.rollback()
        raise

    finally:
        connection.close()