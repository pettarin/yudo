"""Tests for the REST API.

:copyright: Copyright (C) 2026 Alberto Pettarin
:license: GNU General Public License v3.0 (see the LICENSE file for details)
"""

import pytest
from starlette.exceptions import HTTPException
from starlette.requests import Request
from starlette.testclient import TestClient

from tests.conftest import TEST_PASSWORD, TEST_USERNAME
from yudo import api, auth, db

AUTH_URL = api.API_PREFIX + api.AUTH_PATH
NO_STORE = "no-store"


@pytest.fixture
def client() -> TestClient:
    """Create a client of the API, without the Web application behind it."""
    return TestClient(api.api)


def _bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _expire_sessions() -> None:
    with db.connect() as connection:
        connection.execute("UPDATE sessions SET expires_at = 0")


def _request(headers: dict[str, str]) -> Request:
    return Request(
        {
            "type": "http",
            "headers": [(name.lower().encode(), value.encode()) for name, value in headers.items()],
        }
    )


def test_api_leaves_the_other_paths_to_the_web_application(client):
    response = client.get("/api/v2/auth")
    assert response.status_code == 404
    assert response.text == "Not Found"


def test_api_rejects_an_unknown_method(client):
    response = client.get(AUTH_URL)
    assert response.status_code == 405
    assert response.json() == {"error": "Method Not Allowed"}
    assert response.headers["Allow"] == "POST, DELETE"
    assert response.headers["Cache-Control"] == NO_STORE


def test_api_rejects_an_unknown_path(client):
    response = client.get(api.API_PREFIX + "/nope")
    assert response.status_code == 404
    assert response.json() == {"error": "Not Found"}
    assert response.headers["Cache-Control"] == NO_STORE


def test_api_reports_an_unexpected_error_without_its_details(mocker, user):
    mocker.patch.object(auth, "create_session", side_effect=RuntimeError("secret detail"))
    client = TestClient(api.api, raise_server_exceptions=False)
    response = client.post(AUTH_URL, json={"username": TEST_USERNAME, "password": TEST_PASSWORD})
    assert response.status_code == 500
    assert response.json() == {"error": api.INTERNAL_ERROR}
    assert response.headers["Cache-Control"] == NO_STORE


def test_create_token_accepts_valid_credentials(client, user):
    response = client.post(AUTH_URL, json={"username": TEST_USERNAME, "password": TEST_PASSWORD})
    assert response.status_code == 200
    assert response.headers["Cache-Control"] == NO_STORE
    body = response.json()
    assert set(body) == {"access_token", "expires_in", "token_type"}
    assert body["expires_in"] == auth.SESSION_TTL_SECONDS
    assert body["token_type"] == "Bearer"
    assert auth.get_session_username(body["access_token"]) == user


def test_create_token_creates_a_new_token_every_time(client, user):
    credentials = {"username": TEST_USERNAME, "password": TEST_PASSWORD}
    first = client.post(AUTH_URL, json=credentials).json()["access_token"]
    second = client.post(AUTH_URL, json=credentials).json()["access_token"]
    assert first != second
    assert auth.get_session_username(first) == user
    assert auth.get_session_username(second) == user


@pytest.mark.parametrize(
    "content",
    [
        b"",
        b"\xff",
        b"not JSON",
        b"[" * 100_000,
        b"[]",
        b"null",
        b'"yudo"',
        b"{}",
        b'{"username": "yudo"}',
        b'{"password": "yudo"}',
        b'{"username": "yudo", "password": 1}',
        b'{"username": null, "password": "yudo"}',
        b'{"username": ["yudo"], "password": "yudo"}',
    ],
)
def test_create_token_rejects_a_malformed_body(client, user, content):
    response = client.post(AUTH_URL, content=content)
    assert response.status_code == 400
    assert response.json() == {"error": api.INVALID_BODY_ERROR}
    assert response.headers["Cache-Control"] == NO_STORE


@pytest.mark.parametrize(
    ("username", "password"),
    [
        ("", ""),
        ("", TEST_PASSWORD),
        ("nobody", TEST_PASSWORD),
        (TEST_USERNAME, ""),
        (TEST_USERNAME, "wrong"),
    ],
)
def test_create_token_rejects_invalid_credentials(client, user, username, password):
    response = client.post(AUTH_URL, json={"username": username, "password": password})
    assert response.status_code == 401
    assert response.json() == {"error": api.INVALID_CREDENTIALS_ERROR}
    assert response.headers["Cache-Control"] == NO_STORE


def test_delete_token_accepts_the_token_of_a_web_session(client, user):
    token = auth.create_session(user)
    assert client.delete(AUTH_URL, headers=_bearer(token)).status_code == 204
    assert auth.get_session_username(token) is None


def test_delete_token_keeps_the_other_tokens(client, user):
    credentials = {"username": TEST_USERNAME, "password": TEST_PASSWORD}
    first = client.post(AUTH_URL, json=credentials).json()["access_token"]
    second = client.post(AUTH_URL, json=credentials).json()["access_token"]
    assert client.delete(AUTH_URL, headers=_bearer(first)).status_code == 204
    assert auth.get_session_username(first) is None
    assert auth.get_session_username(second) == user


def test_delete_token_rejects_an_expired_token(client, user):
    token = auth.create_session(user)
    _expire_sessions()
    response = client.delete(AUTH_URL, headers=_bearer(token))
    assert response.status_code == 401
    assert response.json() == {"error": api.INVALID_TOKEN_ERROR}


@pytest.mark.parametrize(
    "headers",
    [
        {},
        {"Authorization": ""},
        {"Authorization": "Bearer"},
        {"Authorization": "Bearer "},
        {"Authorization": "Bearer forged"},
        {"Authorization": "Basic eXVkbzp5dWRv"},
        {"Authorization": "forged"},
    ],
)
def test_delete_token_rejects_an_invalid_token(client, user, headers):
    auth.create_session(user)
    response = client.delete(AUTH_URL, headers=headers)
    assert response.status_code == 401
    assert response.json() == {"error": api.INVALID_TOKEN_ERROR}
    assert response.headers["WWW-Authenticate"] == "Bearer"
    assert response.headers["Cache-Control"] == NO_STORE


def test_delete_token_revokes_the_token(client, user):
    token = client.post(
        AUTH_URL, json={"username": TEST_USERNAME, "password": TEST_PASSWORD}
    ).json()["access_token"]
    response = client.delete(AUTH_URL, headers=_bearer(token))
    assert response.status_code == 204
    assert response.content == b""
    assert response.headers["Cache-Control"] == NO_STORE
    assert auth.get_session_username(token) is None
    assert client.delete(AUTH_URL, headers=_bearer(token)).status_code == 401


@pytest.mark.parametrize("scheme", ["Bearer", "bearer", "BEARER"])
def test_require_user_accepts_a_valid_token(user, scheme):
    token = auth.create_session(user)
    assert api.require_user(_request({"Authorization": f"{scheme}  {token} "})) == user


@pytest.mark.parametrize("headers", [{}, {"Authorization": "Bearer forged"}])
def test_require_user_rejects_an_invalid_token(user, headers):
    auth.create_session(user)
    with pytest.raises(HTTPException) as error:
        api.require_user(_request(headers))
    assert error.value.status_code == 401
    assert error.value.headers == {"WWW-Authenticate": "Bearer"}
