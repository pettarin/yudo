"""Tests for the state of the Web application.

:copyright: Copyright (C) 2026 Alberto Pettarin
:license: GNU General Public License v3.0 (see the LICENSE file for details)
"""

import pytest

from tests.conftest import TEST_PASSWORD, TEST_USERNAME
from yudo import auth, db, state
from yudo.state import AuthState


@pytest.fixture
def auth_state() -> AuthState:
    """Create the state of a client that is not authenticated."""
    return AuthState(_reflex_internal_init=True)


def _expire_sessions() -> None:
    with db.connect() as connection:
        connection.execute("UPDATE sessions SET expires_at = 0")


def test_check_session_accepts_a_valid_cookie(auth_state, user):
    auth_state.session_token = auth.create_session(user)
    auth_state.check_session()
    assert auth_state.is_authenticated
    assert auth_state.username == user


def test_check_session_rejects_a_forged_cookie(auth_state, user):
    auth.create_session(user)
    auth_state.session_token = "forged"
    auth_state.check_session()
    assert not auth_state.is_authenticated
    assert auth_state.session_token == ""


def test_check_session_rejects_a_missing_cookie(auth_state, user):
    auth_state.check_session()
    assert not auth_state.is_authenticated


def test_check_session_signs_out_when_the_session_expired(auth_state, user):
    auth_state.session_token = auth.create_session(user)
    auth_state.check_session()
    _expire_sessions()
    auth_state.check_session()
    assert not auth_state.is_authenticated
    assert auth_state.username == ""
    assert auth_state.session_token == ""


@pytest.mark.parametrize("value", ["1", "on", "true", "True", " YES "])
def test_cookie_secure_is_enabled_by_a_true_value(monkeypatch, value):
    monkeypatch.setenv(state.COOKIE_SECURE_ENV_VAR, value)
    assert state._cookie_secure()


@pytest.mark.parametrize("value", ["", "0", "false", "no", "off"])
def test_cookie_secure_is_disabled_by_another_value(monkeypatch, value):
    monkeypatch.setenv(state.COOKIE_SECURE_ENV_VAR, value)
    assert not state._cookie_secure()


def test_cookie_secure_is_disabled_by_default(monkeypatch):
    monkeypatch.delenv(state.COOKIE_SECURE_ENV_VAR, raising=False)
    assert not state._cookie_secure()


async def test_login_accepts_valid_credentials(auth_state, user):
    await auth_state.login({"username": TEST_USERNAME, "password": TEST_PASSWORD})
    assert auth_state.is_authenticated
    assert auth_state.username == user
    assert auth_state.error == ""
    assert auth.get_session_username(auth_state.session_token) == user


async def test_login_clears_the_error_of_a_failed_login(auth_state, user):
    await auth_state.login({"username": TEST_USERNAME, "password": "wrong"})
    await auth_state.login({"username": TEST_USERNAME, "password": TEST_PASSWORD})
    assert auth_state.is_authenticated
    assert auth_state.error == ""


@pytest.mark.parametrize(
    "form_data",
    [
        {},
        {"username": TEST_USERNAME},
        {"username": TEST_USERNAME, "password": "wrong"},
        {"username": "nobody", "password": TEST_PASSWORD},
    ],
)
async def test_login_rejects_invalid_credentials(auth_state, user, form_data):
    await auth_state.login(form_data)
    assert not auth_state.is_authenticated
    assert auth_state.error == state.LOGIN_ERROR
    assert auth_state.session_token == ""


async def test_logout_deletes_the_session(auth_state, user):
    await auth_state.login({"username": TEST_USERNAME, "password": TEST_PASSWORD})
    token = auth_state.session_token
    auth_state.logout()
    assert not auth_state.is_authenticated
    assert auth_state.session_token == ""
    assert auth.get_session_username(token) is None


def test_logout_without_a_session(auth_state):
    auth_state.logout()
    assert not auth_state.is_authenticated


def test_session_cookie_options():
    cookie = AuthState.get_fields()["session_token"].default
    assert cookie.name == state.SESSION_COOKIE_NAME
    assert cookie.max_age == auth.SESSION_TTL_SECONDS
    assert cookie.same_site == "strict"
