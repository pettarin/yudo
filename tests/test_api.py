"""Tests for the REST API.

:copyright: Copyright (C) 2026 Alberto Pettarin
:license: GNU General Public License v3.0 (see the LICENSE file for details)
"""

import pytest
from starlette.exceptions import HTTPException
from starlette.requests import Request
from starlette.testclient import TestClient

from tests.conftest import TEST_PASSWORD, TEST_URL, TEST_USERNAME
from yudo import api, auth, db, downloads, ytdlp

AUTH_URL = api.API_PREFIX + api.AUTH_PATH
DOWNLOADS_URL = api.API_PREFIX + api.DOWNLOADS_PATH
DOWNLOAD_BODY = {"url": TEST_URL, "kind": ytdlp.KIND_VIDEO, "format_id": "18"}
FILE_CONTENT = b"media"
FORMATS_BODY = {"url": TEST_URL}
FORMATS_URL = api.API_PREFIX + api.FORMATS_PATH
NO_STORE = "no-store"
OTHER_USERNAME = "other"


@pytest.fixture
def client() -> TestClient:
    """Create a client of the API, without the Web application behind it."""
    return TestClient(api.api)


@pytest.fixture
def headers(user) -> dict[str, str]:
    """Create the headers that authenticate a request of the test user."""
    return _bearer(auth.create_session(user))


@pytest.fixture
def other_user() -> str:
    """Create a second user, and return its username."""
    auth.create_user(OTHER_USERNAME, "secret")
    return OTHER_USERNAME


@pytest.fixture
def start(mocker):
    """Prevent the downloads from running, and return the mock that starts them."""
    return mocker.patch.object(downloads, "start")


def _bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _complete(username: str, file_name: str = "zoo.mp4") -> downloads.Download:
    """Create a completed download of a user, with its file."""
    download = downloads.create(username, TEST_URL, ytdlp.KIND_VIDEO, "18")
    directory = downloads.get_download_dir(download.id)
    directory.mkdir(parents=True)
    (directory / file_name).write_bytes(FILE_CONTENT)
    _set_download(download.id, downloads.STATUS_COMPLETED, file_name)
    return download


def _cookie(token: str) -> dict[str, str]:
    return {"Cookie": f"{auth.SESSION_COOKIE_NAME}={token}"}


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


def _set_download(download_id: int, status: str, file_name: str = "") -> None:
    with db.connect() as connection:
        connection.execute(
            "UPDATE downloads SET status = ?, file_name = ? WHERE id = ?",
            (status, file_name, download_id),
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


def test_create_download_accepts_the_file_name_and_the_retention(client, headers, user, start):
    body = DOWNLOAD_BODY | {"file_name": " zoo ", "retain": True}
    response = client.post(DOWNLOADS_URL, headers=headers, json=body)
    assert response.status_code == 202
    assert response.json()["file_name"] == "zoo"
    assert response.json()["retain"] is True
    (download,) = downloads.list_for_user(user)
    assert download.file_name == "zoo"
    assert download.retain is True


@pytest.mark.parametrize(
    "content",
    [
        b"",
        b"not JSON",
        b"[]",
        b"{}",
        b'{"url": "https://example.com/v"}',
        b'{"url": "https://example.com/v", "format_id": "18"}',
        b'{"kind": "video", "format_id": "18"}',
        b'{"url": "https://example.com/v", "kind": "video", "format_id": 18}',
        b'{"url": "https://example.com/v", "kind": "video", "format_id": "18", "file_name": 1}',
        b'{"url": "https://example.com/v", "kind": "video", "format_id": "18", "retain": "yes"}',
        b'{"url": "https://example.com/v", "kind": "video", "format_id": "18", "retain": 1}',
        b'{"url": "https://example.com/v", "kind": "video", "format_id": null}',
        b'{"url": "https://example.com/v", "kind": "video", "codec": 264}',
        b'{"url": "https://example.com/v", "kind": "video", "format": null}',
        b'{"url": "https://example.com/v", "kind": "video", "quality": 720}',
        # either a format or the options of a quick download
        b'{"url": "https://example.com/v", "kind": "video", "format_id": "18", "codec": "h264"}',
        b'{"url": "https://example.com/v", "kind": "video", "format_id": "18", "format": "mp4"}',
        b'{"url": "https://example.com/v", "kind": "video", "format_id": "18", "quality": "best"}',
    ],
)
def test_create_download_rejects_a_malformed_body(client, headers, user, start, content):
    response = client.post(DOWNLOADS_URL, headers=headers, content=content)
    assert response.status_code == 400
    assert response.json() == {"error": api.INVALID_DOWNLOAD_ERROR}
    assert downloads.list_for_user(user) == []
    start.assert_not_called()


@pytest.mark.parametrize(
    ("field", "value", "message"),
    [
        ("url", "file:///etc/passwd", "URL"),
        ("kind", "both", "kind"),
        ("format_id", "best/worst", "format"),
        ("file_name", "a" * 151, "file name"),
    ],
)
def test_create_download_rejects_invalid_values(
    client, headers, user, start, field, value, message
):
    response = client.post(DOWNLOADS_URL, headers=headers, json=DOWNLOAD_BODY | {field: value})
    assert response.status_code == 400
    assert message in response.json()["error"]
    assert downloads.list_for_user(user) == []
    start.assert_not_called()


@pytest.mark.parametrize(
    ("body", "message"),
    [
        ({"kind": "video", "codec": "mpeg2"}, "codec of video"),
        ({"kind": "video", "format": "mp3"}, "format of video"),
        ({"kind": "video", "quality": "128k"}, "quality of video"),
        ({"kind": "audio", "codec": "h264"}, "codec of audio"),
        ({"kind": "audio", "format": "mkv"}, "format of audio"),
        ({"kind": "audio", "quality": "720p"}, "quality of audio"),
        ({"kind": "both"}, "kind"),
        ({"kind": "video", "file_name": "a" * 151}, "file name"),
    ],
)
def test_create_download_rejects_invalid_values_of_a_quick_download(
    client, headers, user, start, body, message
):
    response = client.post(DOWNLOADS_URL, headers=headers, json={"url": TEST_URL} | body)
    assert response.status_code == 400
    assert message in response.json()["error"]
    assert downloads.list_for_user(user) == []
    start.assert_not_called()


def test_create_download_requires_a_token(client, user, start):
    response = client.post(DOWNLOADS_URL, json=DOWNLOAD_BODY)
    assert response.status_code == 401
    assert response.json() == {"error": api.INVALID_TOKEN_ERROR}
    assert downloads.list_for_user(user) == []
    start.assert_not_called()


def test_create_download_starts_a_quick_download(client, headers, user, start):
    response = client.post(
        DOWNLOADS_URL,
        headers=headers,
        json={
            "url": TEST_URL,
            "kind": ytdlp.KIND_AUDIO,
            "format": "mp3",
            "quality": "128k",
            "file_name": "song",
            "retain": True,
        },
    )
    assert response.status_code == 202
    assert response.headers["Cache-Control"] == NO_STORE
    (download,) = downloads.list_for_user(user)
    assert response.headers["Location"] == f"{DOWNLOADS_URL}/{download.id}"
    assert response.json() == {
        "codec": "auto",
        "completed_at": None,
        "created_at": download.created_at,
        "error": "",
        "eta_seconds": None,
        "expires_at": None,
        "file_name": "song",
        "file_size": None,
        "format": "mp3",
        "format_id": "",
        "id": download.id,
        "kind": ytdlp.KIND_AUDIO,
        "progress_percent": None,
        "quality": "128k",
        "retain": True,
        "speed_bytes_per_second": None,
        "started_at": None,
        "status": downloads.STATUS_QUEUED,
        "title": "",
        "url": TEST_URL,
    }
    start.assert_called_once_with(download.id)


def test_create_download_starts_a_quick_download_of_the_best_by_default(
    client, headers, user, start
):
    response = client.post(
        DOWNLOADS_URL, headers=headers, json={"url": TEST_URL, "kind": ytdlp.KIND_VIDEO}
    )
    assert response.status_code == 202
    (download,) = downloads.list_for_user(user)
    assert (download.codec, download.format, download.quality) == ("auto", "auto", "best")
    assert download.format_id == ""
    start.assert_called_once_with(download.id)


def test_create_download_starts_the_download(client, headers, user, start):
    response = client.post(DOWNLOADS_URL, headers=headers, json=DOWNLOAD_BODY)
    assert response.status_code == 202
    assert response.headers["Cache-Control"] == NO_STORE
    (download,) = downloads.list_for_user(user)
    assert response.headers["Location"] == f"{DOWNLOADS_URL}/{download.id}"
    assert response.json() == {
        "codec": "",
        "completed_at": None,
        "created_at": download.created_at,
        "error": "",
        "eta_seconds": None,
        "expires_at": None,
        "file_name": "",
        "file_size": None,
        "format": "",
        "format_id": "18",
        "id": download.id,
        "kind": ytdlp.KIND_VIDEO,
        "progress_percent": None,
        "quality": "",
        "retain": False,
        "speed_bytes_per_second": None,
        "started_at": None,
        "status": downloads.STATUS_QUEUED,
        "title": "",
        "url": TEST_URL,
    }
    start.assert_called_once_with(download.id)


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


def test_delete_download_deletes_the_download_and_its_file(client, headers, user):
    download = _complete(user)
    kept = _complete(user)
    response = client.delete(f"{DOWNLOADS_URL}/{download.id}", headers=headers)
    assert response.status_code == 204
    assert response.content == b""
    assert response.headers["Cache-Control"] == NO_STORE
    assert downloads.list_for_user(user) == [downloads.get(user, kept.id)]
    assert not downloads.get_download_dir(download.id).exists()
    assert downloads.get_file_path(downloads.get(user, kept.id)).is_file()
    assert client.get(f"{DOWNLOADS_URL}/{download.id}", headers=headers).status_code == 404
    assert client.delete(f"{DOWNLOADS_URL}/{download.id}", headers=headers).status_code == 404


def test_delete_download_does_not_delete_a_missing_download(client, headers):
    response = client.delete(f"{DOWNLOADS_URL}/42", headers=headers)
    assert response.status_code == 404
    assert response.json() == {"error": api.UNKNOWN_DOWNLOAD_ERROR}


def test_delete_download_does_not_delete_the_download_of_another_user(client, headers, other_user):
    download = _complete(other_user)
    response = client.delete(f"{DOWNLOADS_URL}/{download.id}", headers=headers)
    assert response.status_code == 404
    assert response.json() == {"error": api.UNKNOWN_DOWNLOAD_ERROR}
    assert downloads.get(other_user, download.id) is not None
    assert downloads.get_file_path(downloads.get(other_user, download.id)).is_file()


def test_delete_download_requires_a_token(client, user):
    download = _complete(user)
    response = client.delete(f"{DOWNLOADS_URL}/{download.id}")
    assert response.status_code == 401
    assert response.json() == {"error": api.INVALID_TOKEN_ERROR}
    assert downloads.get(user, download.id) is not None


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


def test_get_download_does_not_return_a_missing_download(client, headers):
    response = client.get(f"{DOWNLOADS_URL}/42", headers=headers)
    assert response.status_code == 404
    assert response.json() == {"error": api.UNKNOWN_DOWNLOAD_ERROR}
    assert response.headers["Cache-Control"] == NO_STORE


def test_get_download_does_not_return_the_download_of_another_user(client, headers, other_user):
    download = downloads.create(other_user, TEST_URL, ytdlp.KIND_VIDEO, "18")
    response = client.get(f"{DOWNLOADS_URL}/{download.id}", headers=headers)
    assert response.status_code == 404
    assert response.json() == {"error": api.UNKNOWN_DOWNLOAD_ERROR}


@pytest.mark.parametrize("download_id", ["abc", "1.5", "-1", "1/files"])
def test_get_download_rejects_an_invalid_identifier(client, headers, user, download_id):
    downloads.create(user, TEST_URL, ytdlp.KIND_VIDEO, "18")
    response = client.get(f"{DOWNLOADS_URL}/{download_id}", headers=headers)
    assert response.status_code == 404
    assert response.json() == {"error": "Not Found"}


def test_get_download_requires_a_token(client, user):
    download = downloads.create(user, TEST_URL, ytdlp.KIND_VIDEO, "18")
    response = client.get(f"{DOWNLOADS_URL}/{download.id}")
    assert response.status_code == 401
    assert response.json() == {"error": api.INVALID_TOKEN_ERROR}
    assert response.headers["WWW-Authenticate"] == "Bearer"


def test_get_download_returns_the_status_of_the_download(client, headers, user, mocker):
    path = downloads.get_download_dir(1) / "zoo.mp4"
    path.parent.mkdir(parents=True)
    path.write_bytes(FILE_CONTENT)
    mocker.patch.object(
        ytdlp, "download", return_value=ytdlp.Downloaded(path=path, title="Me at the zoo")
    )
    download = downloads.create(user, TEST_URL, ytdlp.KIND_VIDEO, "18", file_name="zoo")
    downloads.run(download.id)
    response = client.get(f"{DOWNLOADS_URL}/{download.id}", headers=headers)
    assert response.status_code == 200
    assert response.headers["Cache-Control"] == NO_STORE
    body = response.json()
    assert "username" not in body
    assert body["status"] == downloads.STATUS_COMPLETED
    assert body["file_name"] == "zoo.mp4"
    assert body["file_size"] == len(FILE_CONTENT)
    assert body["progress_percent"] == 100
    assert body["title"] == "Me at the zoo"
    assert body["created_at"] <= body["started_at"] <= body["completed_at"]
    assert body["expires_at"] == body["completed_at"] + downloads.RETENTION_SECONDS


def test_get_file_accepts_the_session_cookie(client, user):
    download = _complete(user)
    response = client.get(
        api.get_file_route(download.id), headers=_cookie(auth.create_session(user))
    )
    assert response.status_code == 200
    assert response.content == FILE_CONTENT


def test_get_file_does_not_return_a_file_that_was_deleted(client, headers, user):
    download = _complete(user)
    (downloads.get_download_dir(download.id) / "zoo.mp4").unlink()
    response = client.get(api.get_file_route(download.id), headers=headers)
    assert response.status_code == 410
    assert response.json() == {"error": api.FILE_GONE_ERROR}
    assert response.headers["Cache-Control"] == NO_STORE


def test_get_file_does_not_return_the_directory_of_the_download(client, headers, user):
    download = _complete(user)
    _set_download(download.id, downloads.STATUS_COMPLETED, "")
    response = client.get(api.get_file_route(download.id), headers=headers)
    assert response.status_code == 410
    assert response.json() == {"error": api.FILE_GONE_ERROR}


def test_get_file_does_not_return_the_file_of_a_missing_download(client, headers):
    response = client.get(api.get_file_route(42), headers=headers)
    assert response.status_code == 404
    assert response.json() == {"error": api.UNKNOWN_DOWNLOAD_ERROR}


def test_get_file_does_not_return_the_file_of_an_expired_download(client, headers, user):
    download = _complete(user)
    _set_download(download.id, downloads.STATUS_EXPIRED, "zoo.mp4")
    response = client.get(api.get_file_route(download.id), headers=headers)
    assert response.status_code == 410
    assert response.json() == {"error": api.FILE_GONE_ERROR}


@pytest.mark.parametrize("authenticate", [_bearer, _cookie])
def test_get_file_does_not_return_the_file_of_another_user(client, user, other_user, authenticate):
    download = _complete(other_user)
    response = client.get(
        api.get_file_route(download.id), headers=authenticate(auth.create_session(user))
    )
    assert response.status_code == 404
    assert response.json() == {"error": api.UNKNOWN_DOWNLOAD_ERROR}


@pytest.mark.parametrize(
    "status",
    [downloads.STATUS_DOWNLOADING, downloads.STATUS_FAILED, downloads.STATUS_QUEUED],
)
def test_get_file_does_not_return_the_file_of_an_unfinished_download(client, headers, user, status):
    download = _complete(user)
    _set_download(download.id, status, "zoo.mp4")
    response = client.get(api.get_file_route(download.id), headers=headers)
    assert response.status_code == 409
    assert response.json() == {"error": f'The download has no file: its status is "{status}".'}
    assert response.headers["Cache-Control"] == NO_STORE


@pytest.mark.parametrize(
    ("file_name", "media_type"),
    [
        ("zoo.mp4", "video/mp4"),
        ("zoo.mp3", "audio/mpeg"),
        ("zoo.unknown-extension", api.OCTET_STREAM),
    ],
)
def test_get_file_guesses_the_media_type_from_the_name(
    client, headers, user, file_name, media_type
):
    download = _complete(user, file_name)
    response = client.get(api.get_file_route(download.id), headers=headers)
    assert response.status_code == 200
    assert response.headers["Content-Type"] == media_type


def test_get_file_prefers_the_token_to_the_session_cookie(client, user):
    download = _complete(user)
    response = client.get(
        api.get_file_route(download.id),
        headers=_bearer("unknown") | _cookie(auth.create_session(user)),
    )
    assert response.status_code == 401
    assert response.json() == {"error": api.INVALID_TOKEN_ERROR}


@pytest.mark.parametrize("authenticate", [_bearer, _cookie])
def test_get_file_rejects_an_expired_session(client, user, authenticate):
    download = _complete(user)
    token = auth.create_session(user)
    _expire_sessions()
    response = client.get(api.get_file_route(download.id), headers=authenticate(token))
    assert response.status_code == 401
    assert response.json() == {"error": api.INVALID_TOKEN_ERROR}


@pytest.mark.parametrize("headers", [{}, _cookie(""), _cookie("unknown"), {"Cookie": "other=1"}])
def test_get_file_requires_a_token_or_the_session_cookie(client, user, headers):
    download = _complete(user)
    response = client.get(api.get_file_route(download.id), headers=headers)
    assert response.status_code == 401
    assert response.json() == {"error": api.INVALID_TOKEN_ERROR}
    assert response.headers["WWW-Authenticate"] == "Bearer"
    assert response.headers["Cache-Control"] == NO_STORE


def test_get_file_returns_a_part_of_the_file(client, headers, user):
    download = _complete(user)
    response = client.get(api.get_file_route(download.id), headers=headers | {"Range": "bytes=1-3"})
    assert response.status_code == 206
    assert response.content == FILE_CONTENT[1:4]
    assert response.headers["Content-Range"] == f"bytes 1-3/{len(FILE_CONTENT)}"


@pytest.mark.parametrize(
    ("file_name", "disposition"),
    [
        ("zoo.mp4", 'attachment; filename="zoo.mp4"'),
        ("Me at the zoo.mp4", "attachment; filename*=utf-8''Me%20at%20the%20zoo.mp4"),
        ("zoo è.mp4", "attachment; filename*=utf-8''zoo%20%C3%A8.mp4"),
    ],
)
def test_get_file_returns_the_file_as_an_attachment(client, headers, user, file_name, disposition):
    download = _complete(user, file_name)
    response = client.get(api.get_file_route(download.id), headers=headers)
    assert response.status_code == 200
    assert response.content == FILE_CONTENT
    assert response.headers["Accept-Ranges"] == "bytes"
    assert response.headers["Cache-Control"] == NO_STORE
    assert response.headers["Content-Disposition"] == disposition
    assert response.headers["Content-Length"] == str(len(FILE_CONTENT))


def test_get_file_route_is_the_path_of_the_file_of_a_download(client, headers, user):
    assert api.get_file_route(7) == f"{DOWNLOADS_URL}/7/file"


def test_list_downloads_lists_a_page_of_the_downloads(client, headers, user):
    first, second, third = (
        downloads.create(user, TEST_URL, ytdlp.KIND_VIDEO, "18").id for _ in range(3)
    )
    for params, ids, limit, offset in (
        ({"limit": "2"}, [third, second], 2, 0),
        ({"limit": "2", "offset": "2"}, [first], 2, 2),
        ({"limit": "2", "offset": "4"}, [], 2, 4),
        ({"offset": "1"}, [second, first], None, 1),
    ):
        response = client.get(DOWNLOADS_URL, headers=headers, params=params)
        assert response.status_code == 200
        body = response.json()
        assert [download["id"] for download in body["downloads"]] == ids
        assert body["limit"] == limit
        assert body["offset"] == offset
        assert body["total"] == 3


@pytest.mark.parametrize(
    "query",
    [
        "status=failed,completed",
        "status=failed&status=completed",
        "status=%20failed%20,,completed,failed",
    ],
)
def test_list_downloads_lists_the_downloads_in_the_statuses(client, headers, user, query):
    failed, _, completed = (
        downloads.create(user, TEST_URL, ytdlp.KIND_VIDEO, "18").id for _ in range(3)
    )
    with db.connect() as connection:
        connection.execute("UPDATE downloads SET status = 'failed' WHERE id = ?", (failed,))
        connection.execute("UPDATE downloads SET status = 'completed' WHERE id = ?", (completed,))
    response = client.get(f"{DOWNLOADS_URL}?{query}&limit=1", headers=headers)
    assert response.status_code == 200
    body = response.json()
    assert [download["id"] for download in body["downloads"]] == [completed]
    assert body["total"] == 2
    response = client.get(f"{DOWNLOADS_URL}?status=", headers=headers)
    assert response.json()["total"] == 3


def test_list_downloads_lists_the_downloads_of_the_user(client, headers, user, other_user):
    first = downloads.create(user, TEST_URL, ytdlp.KIND_VIDEO, "18")
    downloads.create(other_user, TEST_URL, ytdlp.KIND_VIDEO, "18")
    last = downloads.create(user, TEST_URL, ytdlp.KIND_AUDIO, "140")
    response = client.get(DOWNLOADS_URL, headers=headers)
    assert response.status_code == 200
    assert response.headers["Cache-Control"] == NO_STORE
    body = response.json()
    assert [download["id"] for download in body["downloads"]] == [last.id, first.id]
    assert all("username" not in download for download in body["downloads"])
    assert body["limit"] is None
    assert body["offset"] == 0
    assert body["total"] == 2


@pytest.mark.parametrize(
    ("query", "message"),
    [
        ("limit=", api.INVALID_PAGINATION_ERROR),
        ("limit=ten", api.INVALID_PAGINATION_ERROR),
        ("limit=1.5", api.INVALID_PAGINATION_ERROR),
        ("offset=one", api.INVALID_PAGINATION_ERROR),
        ("limit=0", "Invalid limit: 0 (it must be at least 1)"),
        ("limit=-2", "Invalid limit: -2 (it must be at least 1)"),
        (
            "limit=99999999999999999999",
            "Invalid limit: 99999999999999999999 (it must be at least 1)",
        ),
        ("offset=-1", "Invalid offset: -1 (it cannot be negative)"),
        (
            "status=done",
            "Unknown status: 'done' (valid: completed, downloading, expired, failed, queued)",
        ),
    ],
)
def test_list_downloads_rejects_invalid_values(client, headers, user, query, message):
    downloads.create(user, TEST_URL, ytdlp.KIND_VIDEO, "18")
    response = client.get(f"{DOWNLOADS_URL}?{query}", headers=headers)
    assert response.status_code == 400
    assert response.json() == {"error": message}
    assert response.headers["Cache-Control"] == NO_STORE


@pytest.mark.parametrize("authenticate", [lambda token: {}, _cookie])
def test_list_downloads_requires_a_token(client, user, authenticate):
    response = client.get(DOWNLOADS_URL, headers=authenticate(auth.create_session(user)))
    assert response.status_code == 401
    assert response.json() == {"error": api.INVALID_TOKEN_ERROR}


def test_list_downloads_without_downloads(client, headers):
    response = client.get(DOWNLOADS_URL, headers=headers)
    assert response.status_code == 200
    assert response.json() == {"downloads": [], "limit": None, "offset": 0, "total": 0}


def test_list_formats_lists_the_formats(client, headers, fake_ytdlp):
    response = client.post(FORMATS_URL, headers=headers, json=FORMATS_BODY)
    assert response.status_code == 200
    assert response.headers["Cache-Control"] == NO_STORE
    body = response.json()
    assert set(body) == {"audio_formats", "duration_seconds", "title", "url", "video_formats"}
    assert body["duration_seconds"] == 19
    assert body["title"] == "Me at the zoo"
    assert body["url"] == TEST_URL
    assert [fmt["id"] for fmt in body["video_formats"]] == [
        "299",
        "137",
        "hls-720",
        "18",
        "242",
        "160",
        "http-0",
    ]
    assert [fmt["id"] for fmt in body["audio_formats"]] == ["140", "249", "139", "233"]
    assert body["audio_formats"][0] == {
        "audio_codec": "mp4a",
        "bitrate_kbps": 130,
        "details": "m4a · mp4a · 3.1 MB · medium",
        "ext": "m4a",
        "fps": None,
        "has_audio": True,
        "id": "140",
        "label": "130 kbps · 44.1 kHz · m4a · mp4a · 3.1 MB · medium",
        "note": "medium",
        "resolution": "",
        "sample_rate_hz": 44100,
        "size_bytes": 3092880,
        "summary": "130 kbps · 44.1 kHz",
        "video_codec": "",
    }
    assert fake_ytdlp.calls == [(TEST_URL, False)]


@pytest.mark.parametrize(
    "content",
    [
        b"",
        b"not JSON",
        b"[]",
        b"{}",
        b'{"kind": "video"}',
        b'{"url": 1}',
        b'{"url": null}',
    ],
)
def test_list_formats_rejects_a_malformed_body(client, headers, fake_ytdlp, content):
    response = client.post(FORMATS_URL, headers=headers, content=content)
    assert response.status_code == 400
    assert response.json() == {"error": api.INVALID_FORMATS_ERROR}
    assert fake_ytdlp.calls == []


def test_list_formats_rejects_a_url_that_cannot_be_analyzed(client, headers, mocker):
    mocker.patch.object(ytdlp, "analyze", side_effect=ytdlp.YtdlpError("Unsupported URL"))
    response = client.post(FORMATS_URL, headers=headers, json=FORMATS_BODY)
    assert response.status_code == 422
    assert response.json() == {"error": "Unsupported URL"}
    assert response.headers["Cache-Control"] == NO_STORE


def test_list_formats_rejects_an_invalid_url(client, headers, fake_ytdlp):
    response = client.post(FORMATS_URL, headers=headers, json={"url": "file:///etc/passwd"})
    assert response.status_code == 400
    assert "URL" in response.json()["error"]
    assert fake_ytdlp.calls == []


def test_list_formats_requires_a_token(client, user, fake_ytdlp):
    response = client.post(FORMATS_URL, json=FORMATS_BODY)
    assert response.status_code == 401
    assert response.json() == {"error": api.INVALID_TOKEN_ERROR}
    assert fake_ytdlp.calls == []


def test_patch_download_changes_whether_the_file_is_retained(client, headers, user):
    download = _complete(user)
    with db.connect() as connection:
        connection.execute("UPDATE downloads SET expires_at = 12345")
    response = client.patch(
        f"{DOWNLOADS_URL}/{download.id}", json={"retain": True}, headers=headers
    )
    assert response.status_code == 200
    assert response.headers["Cache-Control"] == NO_STORE
    body = response.json()
    assert "username" not in body
    assert body["id"] == download.id
    assert body["retain"] is True
    assert body["expires_at"] is None
    assert downloads.get(user, download.id).retain is True
    response = client.patch(
        f"{DOWNLOADS_URL}/{download.id}", json={"retain": False}, headers=headers
    )
    assert response.status_code == 200
    body = response.json()
    assert body["retain"] is False
    # the file is deleted 1 hour after the change
    assert body["expires_at"] > 12345
    assert body == client.get(f"{DOWNLOADS_URL}/{download.id}", headers=headers).json()


def test_patch_download_does_not_change_a_missing_download(client, headers):
    response = client.patch(f"{DOWNLOADS_URL}/42", json={"retain": True}, headers=headers)
    assert response.status_code == 404
    assert response.json() == {"error": api.UNKNOWN_DOWNLOAD_ERROR}


def test_patch_download_does_not_change_the_download_of_another_user(client, headers, other_user):
    download = _complete(other_user)
    response = client.patch(
        f"{DOWNLOADS_URL}/{download.id}", json={"retain": True}, headers=headers
    )
    assert response.status_code == 404
    assert response.json() == {"error": api.UNKNOWN_DOWNLOAD_ERROR}
    assert downloads.get(other_user, download.id).retain is False


@pytest.mark.parametrize("status", [downloads.STATUS_EXPIRED, downloads.STATUS_FAILED])
def test_patch_download_rejects_a_download_that_has_no_file_anymore(client, headers, user, status):
    download = downloads.create(user, TEST_URL, ytdlp.KIND_VIDEO, "18")
    _set_download(download.id, status)
    response = client.patch(
        f"{DOWNLOADS_URL}/{download.id}", json={"retain": True}, headers=headers
    )
    assert response.status_code == 409
    assert response.json() == {"error": api.NOT_RETAINABLE_ERROR.format(status=status)}
    assert downloads.get(user, download.id).retain is False


@pytest.mark.parametrize(
    "content",
    [
        b"",
        b"not JSON",
        b"[]",
        b"null",
        b"true",
        b"{}",
        b'{"retain": "yes"}',
        b'{"retain": 1}',
        b'{"retain": null}',
        b'{"retain": true, "title": "Another title"}',
        b'{"retained": true}',
    ],
)
def test_patch_download_rejects_a_malformed_body(client, headers, user, content):
    download = _complete(user)
    response = client.patch(f"{DOWNLOADS_URL}/{download.id}", content=content, headers=headers)
    assert response.status_code == 400
    assert response.json() == {"error": api.INVALID_RETAIN_ERROR}
    assert downloads.get(user, download.id).retain is False


def test_patch_download_requires_a_token(client, user):
    download = _complete(user)
    response = client.patch(f"{DOWNLOADS_URL}/{download.id}", json={"retain": True})
    assert response.status_code == 401
    assert response.json() == {"error": api.INVALID_TOKEN_ERROR}
    assert downloads.get(user, download.id).retain is False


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
