"""Access to the SQLite DB of yudo.

:copyright: Copyright (C) 2026 Alberto Pettarin
:license: GNU General Public License v3.0 (see the LICENSE file for details)
"""

import os
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

DB_PATH_DEFAULT = "yudo.sqlite3"
DB_PATH_ENV_VAR = "YUDO_DB_PATH"
SCHEMA = """
CREATE TABLE IF NOT EXISTS downloads (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    url TEXT NOT NULL,
    kind TEXT NOT NULL,
    format_id TEXT NOT NULL,
    codec TEXT NOT NULL,
    format TEXT NOT NULL,
    quality TEXT NOT NULL,
    title TEXT NOT NULL,
    file_name TEXT NOT NULL,
    retain INTEGER NOT NULL,
    status TEXT NOT NULL,
    error TEXT NOT NULL,
    created_at INTEGER NOT NULL,
    started_at INTEGER,
    completed_at INTEGER,
    expires_at INTEGER,
    file_size INTEGER,
    progress_percent INTEGER,
    speed_bytes_per_second INTEGER,
    eta_seconds INTEGER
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
