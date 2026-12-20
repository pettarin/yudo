"""Tests for users, passwords, and login sessions.

:copyright: Copyright (C) 2026 Alberto Pettarin
:license: GNU General Public License v3.0 (see the LICENSE file for details)
"""

import time

import pytest

from tests.conftest import TEST_PASSWORD, TEST_USERNAME
from yudo import auth, db


def _count_sessions() -> int:
    with db.connect() as connection:
        return int(connection.execute("SELECT COUNT(*) FROM sessions").fetchone()[0])


def _expire_sessions() -> None:
    with db.connect() as connection:
        connection.execute("UPDATE sessions SET expires_at = ?", (int(time.time()) - 1,))


def test_authenticate_accepts_valid_credentials(user):
    assert auth.authenticate(TEST_USERNAME, TEST_PASSWORD) == user


@pytest.mark.parametrize(
    ("username", "password"),
    [
        ("", ""),
        ("", TEST_PASSWORD),
        ("nobody", TEST_PASSWORD),
        (TEST_USERNAME, ""),
        (TEST_USERNAME, "wrong"),
        (TEST_USERNAME.upper(), TEST_PASSWORD),
    ],
)
def test_authenticate_rejects_invalid_credentials(user, username, password):
    assert auth.authenticate(username, password) is None


def test_authenticate_checks_a_password_for_an_unknown_user(mocker):
    verify_password = mocker.spy(auth, "verify_password")
    assert auth.authenticate("nobody", "secret") is None
    verify_password.assert_called_once_with("secret", auth._dummy_password_hash())


def test_create_session_deletes_expired_sessions(user):
    auth.create_session(user)
    _expire_sessions()
    auth.create_session(user)
    assert _count_sessions() == 1


def test_create_session_rejects_an_unknown_user():
    with pytest.raises(auth.UnknownUserError):
        auth.create_session("nobody")
    assert _count_sessions() == 0


def test_create_session_returns_distinct_tokens(user):
    assert auth.create_session(user) != auth.create_session(user)
    assert _count_sessions() == 2


def test_create_session_stores_only_the_hash_of_the_token(user):
    token = auth.create_session(user)
    with db.connect() as connection:
        (token_hash,) = connection.execute("SELECT token_hash FROM sessions").fetchone()
    assert token_hash == auth._hash_token(token)
    assert token not in token_hash


@pytest.mark.parametrize(("username", "password"), [("", "secret"), ("alice", ""), ("", "")])
def test_create_user_rejects_empty_values(username, password):
    with pytest.raises(ValueError, match="must not be empty"):
        auth.create_user(username, password)


def test_create_user_rejects_a_taken_username(user):
    with pytest.raises(auth.UserExistsError):
        auth.create_user(user, "another")
    assert auth.authenticate(user, TEST_PASSWORD) == user


def test_create_user_stores_a_hash_of_the_password(user):
    with db.connect() as connection:
        (password_hash,) = connection.execute("SELECT password_hash FROM users").fetchone()
    assert password_hash.startswith("scrypt$")
    assert auth.verify_password(TEST_PASSWORD, password_hash)


def test_delete_session_ignores_an_unknown_token(user):
    token = auth.create_session(user)
    auth.delete_session("unknown")
    assert auth.get_session_username(token) == user


def test_delete_session_invalidates_the_token(user):
    token = auth.create_session(user)
    auth.delete_session(token)
    assert auth.get_session_username(token) is None


def test_get_session_username_accepts_a_valid_token(user):
    assert auth.get_session_username(auth.create_session(user)) == user


def test_get_session_username_rejects_an_expired_token(user):
    token = auth.create_session(user)
    _expire_sessions()
    assert auth.get_session_username(token) is None


@pytest.mark.parametrize("token", ["", "unknown"])
def test_get_session_username_rejects_an_unknown_token(user, token):
    auth.create_session(user)
    assert auth.get_session_username(token) is None


def test_hash_password_uses_a_random_salt():
    assert auth.hash_password("secret") != auth.hash_password("secret")


def test_verify_password_accepts_the_hashed_password():
    assert auth.verify_password("secret", auth.hash_password("secret"))


def test_verify_password_rejects_another_password():
    assert not auth.verify_password("Secret", auth.hash_password("secret"))


@pytest.mark.parametrize(
    "password_hash",
    [
        "",
        "secret",
        "bcrypt$16384$8$1$c2FsdA==$ZGlnZXN0",
        "scrypt$16384$8$1$c2FsdA==$not base64",
        "scrypt$3$8$1$c2FsdA==$ZGlnZXN0",
        "scrypt$n$8$1$c2FsdA==$ZGlnZXN0",
    ],
)
def test_verify_password_rejects_a_malformed_hash(password_hash):
    assert not auth.verify_password("secret", password_hash)
