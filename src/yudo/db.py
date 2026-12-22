"""Access to the SQLite DB of yudo.

:copyright: Copyright (C) 2026 Alberto Pettarin
:license: GNU General Public License v3.0 (see the LICENSE file for details)
"""

import os
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

# the columns of the downloads that a DB created by a previous version does not have
ADDED_DOWNLOADS_COLUMNS = ("codec", "format", "quality")
DB_PATH_DEFAULT = "yudo.sqlite3"
DB_PATH_ENV_VAR = "YUDO_DB_PATH"
SCHEMA = """
CREATE TABLE IF NOT EXISTS downloads (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    url TEXT NOT NULL,
    kind TEXT NOT NULL,
    format_id TEXT NOT NULL,
    title TEXT NOT NULL,
    file_name TEXT NOT NULL,
    retain INTEGER NOT NULL,
    status TEXT NOT NULL,
    error TEXT NOT NULL,
    created_at INTEGER NOT NULL,
    completed_at INTEGER,
    expires_at INTEGER,
    codec TEXT NOT NULL DEFAULT '',
    format TEXT NOT NULL DEFAULT '',
    quality TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY,
    username TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    created_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS sessions (
    token_hash TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    created_at INTEGER NOT NULL,
    expires_at INTEGER NOT NULL
);
"""


def _migrate(connection: sqlite3.Connection) -> None:
    """Add to the tables the columns that a DB created by a previous version does not have.

    Args:
        connection: The connection to the DB, whose tables exist.
    """
    columns = {row[1] for row in connection.execute("PRAGMA table_info(downloads)")}
    for column in ADDED_DOWNLOADS_COLUMNS:
        if column not in columns:
            connection.execute(
                f"ALTER TABLE downloads ADD COLUMN {column} TEXT NOT NULL DEFAULT ''"
            )


@contextmanager
def connect() -> Iterator[sqlite3.Connection]:
    """Open a connection to the DB, creating the DB and its tables if needed.

    The transaction is committed when the block ends, or rolled back
    if the block raises. The connection is closed in both cases.

    Yields:
        The connection to the DB.
    """
    path = get_db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path)
    try:
        connection.execute("PRAGMA foreign_keys = ON")
        connection.executescript(SCHEMA)
        _migrate(connection)
        with connection:
            yield connection
    finally:
        connection.close()


def get_db_path() -> Path:
    """Get the path of the SQLite DB file.

    Returns:
        The value of the YUDO_DB_PATH environment variable if set,
        otherwise ``yudo.sqlite3`` in the current working directory.
    """
    return Path(os.environ.get(DB_PATH_ENV_VAR) or DB_PATH_DEFAULT)
