"""Fixtures shared by the tests for yudo.

:copyright: Copyright (C) 2026 Alberto Pettarin
:license: GNU General Public License v3.0 (see the LICENSE file for details)
"""

from pathlib import Path

import pytest

from yudo import auth, db

TEST_PASSWORD = "yudo"
TEST_USERNAME = "yudo"


@pytest.fixture(autouse=True)
def db_path(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Make every test use its own, initially missing, DB file."""
    path = tmp_path / "data" / "yudo.sqlite3"
    monkeypatch.setenv(db.DB_PATH_ENV_VAR, str(path))
    return path


@pytest.fixture
def user() -> str:
    """Create the test user, and return its username."""
    auth.create_user(TEST_USERNAME, TEST_PASSWORD)
    return TEST_USERNAME
