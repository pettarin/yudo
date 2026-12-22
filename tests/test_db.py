"""Tests for the access to the SQLite DB.

:copyright: Copyright (C) 2026 Alberto Pettarin
:license: GNU General Public License v3.0 (see the LICENSE file for details)
"""

import sqlite3
from pathlib import Path

import pytest

from yudo import db

# the tables that a DB had before the quick downloads, with one download
OLDER_DB = """
CREATE TABLE users (
    id INTEGER PRIMARY KEY,
    username TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    created_at INTEGER NOT NULL
);
CREATE TABLE downloads (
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
    expires_at INTEGER
);
INSERT INTO users (username, password_hash, created_at) VALUES ('alice', 'hash', 0);
INSERT INTO downloads (user_id, url, kind, format_id, title, file_name, retain, status, error,
    created_at) VALUES (1, 'https://example.com/v', 'video', '18', 'T', '', 0, 'queued', '', 0);
"""


def _insert_user(connection: sqlite3.Connection, username: str) -> None:
    connection.execute(
        "INSERT INTO users (username, password_hash, created_at) VALUES (?, 'hash', 0)",
        (username,),
    )


def _usernames() -> list[str]:
    with db.connect() as connection:
        return [row[0] for row in connection.execute("SELECT username FROM users")]


def test_connect_adds_the_missing_columns_to_an_older_db(db_path):
    db_path.parent.mkdir(parents=True)
    older = sqlite3.connect(db_path)
    older.executescript(OLDER_DB)
    older.close()
    # the second time, the columns are there already
    for _ in range(2):
        with db.connect() as connection:
            rows = connection.execute(
                "SELECT format_id, title, codec, format, quality FROM downloads"
            ).fetchall()
        assert rows == [("18", "T", "", "", "")]
    assert _usernames() == ["alice"]


def test_connect_closes_the_connection():
    with db.connect() as connection:
        pass
    with pytest.raises(sqlite3.ProgrammingError):
        connection.execute("SELECT 1")


def test_connect_commits_when_the_block_ends():
    with db.connect() as connection:
        _insert_user(connection, "alice")
    assert _usernames() == ["alice"]


def test_connect_creates_the_db_file_and_its_directory(db_path):
    assert not db_path.parent.exists()
    with db.connect():
        pass
    assert db_path.is_file()


def test_connect_creates_the_tables():
    with db.connect() as connection:
        tables = {
            row[0]
            for row in connection.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
        }
    assert tables == {"downloads", "sessions", "users"}


def test_connect_creates_the_tables_with_the_columns_added_to_the_older_dbs():
    with db.connect() as connection:
        columns = {row[1] for row in connection.execute("PRAGMA table_info(downloads)")}
    assert columns.issuperset(db.ADDED_DOWNLOADS_COLUMNS)


def test_connect_enforces_foreign_keys():
    with pytest.raises(sqlite3.IntegrityError), db.connect() as connection:
        connection.execute(
            "INSERT INTO sessions (token_hash, user_id, created_at, expires_at) "
            "VALUES ('hash', 42, 0, 0)"
        )


def test_connect_rolls_back_when_the_block_raises():
    with pytest.raises(RuntimeError), db.connect() as connection:
        _insert_user(connection, "alice")
        raise RuntimeError
    assert _usernames() == []


def test_get_db_path_defaults_to_the_current_directory(monkeypatch):
    monkeypatch.delenv(db.DB_PATH_ENV_VAR)
    assert db.get_db_path() == Path(db.DB_PATH_DEFAULT)


def test_get_db_path_ignores_an_empty_environment_variable(monkeypatch):
    monkeypatch.setenv(db.DB_PATH_ENV_VAR, "")
    assert db.get_db_path() == Path(db.DB_PATH_DEFAULT)


def test_get_db_path_reads_the_environment_variable(db_path):
    assert db.get_db_path() == db_path
