"""Tests for the state of the Web application.

:copyright: Copyright (C) 2026 Alberto Pettarin
:license: GNU General Public License v3.0 (see the LICENSE file for details)
"""

import pytest

from tests.conftest import TEST_PASSWORD, TEST_URL, TEST_USERNAME
from yudo import auth, db, downloads, state, ytdlp
from yudo.state import AuthState, DownloadState

ANALYSIS = ytdlp.Analysis(
    duration_seconds=19,
    formats=[
        ytdlp.Format(
            audio_codec="",
            bitrate_kbps=None,
            ext="mp4",
            fps=None,
            has_audio=False,
            id=format_id,
            label=f"label of {format_id}",
            note="",
            resolution="",
            sample_rate_hz=None,
            size_bytes=None,
            video_codec="avc1",
        )
        for format_id in ("137", "18")
    ],
    kind=ytdlp.KIND_VIDEO,
    title="Me at the zoo",
    url=TEST_URL,
)
ANALYSIS_FORM = {"url": TEST_URL, "kind": ytdlp.KIND_VIDEO}


@pytest.fixture
def auth_state() -> AuthState:
    """Create the state of a client that is not authenticated."""
    return AuthState(_reflex_internal_init=True)


@pytest.fixture
def download_state(auth_state, user, mocker) -> DownloadState:
    """Create the state of a client that is authenticated, and analyzed a URL."""
    auth_state.session_token = auth.create_session(user)
    auth_state.username = user
    mocker.patch.object(downloads, "start")
    download_state = auth_state.substates[DownloadState.get_name()]
    download_state.analyzed_kind = ANALYSIS.kind
    download_state.analyzed_title = ANALYSIS.title
    download_state.analyzed_url = ANALYSIS.url
    download_state.formats = ANALYSIS.formats
    return download_state


async def _analyze(download_state: DownloadState, form_data: dict[str, str]) -> list[bool]:
    """Run an analysis, and return whether it was shown as running at every update."""
    return [download_state.is_analyzing async for _ in download_state.analyze(form_data)]


def _expire_sessions() -> None:
    with db.connect() as connection:
        connection.execute("UPDATE sessions SET expires_at = 0")


async def test_analyze_clears_the_previous_analysis(download_state, mocker):
    download_state.confirmation = "started"
    download_state.download_error = "error"
    mocker.patch.object(ytdlp, "analyze", side_effect=ytdlp.YtdlpError("Unsupported URL"))
    await _analyze(download_state, ANALYSIS_FORM)
    assert download_state.analysis_error == "Unsupported URL"
    assert download_state.analyzed_kind == ""
    assert download_state.analyzed_title == ""
    assert download_state.analyzed_url == ""
    assert download_state.confirmation == ""
    assert download_state.download_error == ""
    assert download_state.formats == []
    assert not download_state.has_formats
    assert not download_state.is_analyzing


async def test_analyze_lists_the_formats(download_state, mocker):
    download_state.analysis_error = "error"
    download_state.formats = []
    analyze = mocker.patch.object(ytdlp, "analyze", return_value=ANALYSIS)
    assert await _analyze(download_state, {"url": TEST_URL, "kind": ytdlp.KIND_AUDIO}) == [True]
    analyze.assert_called_once_with(TEST_URL, ytdlp.KIND_AUDIO)
    assert download_state.analysis_error == ""
    assert download_state.analyzed_kind == ANALYSIS.kind
    assert download_state.analyzed_title == ANALYSIS.title
    assert download_state.analyzed_url == ANALYSIS.url
    assert download_state.formats == ANALYSIS.formats
    assert download_state.has_formats
    assert not download_state.is_analyzing


@pytest.mark.parametrize("form_data", [{}, {"url": "not a URL", "kind": ytdlp.KIND_VIDEO}])
async def test_analyze_rejects_invalid_values(download_state, fake_ytdlp, form_data):
    await _analyze(download_state, form_data)
    assert download_state.analysis_error != ""
    assert not download_state.has_formats
    assert not download_state.is_analyzing
    assert fake_ytdlp.calls == []


async def test_analyze_signs_out_when_the_session_expired(auth_state, download_state, mocker):
    analyze = mocker.patch.object(ytdlp, "analyze", return_value=ANALYSIS)
    _expire_sessions()
    assert await _analyze(download_state, ANALYSIS_FORM) == []
    analyze.assert_not_called()
    assert not auth_state.is_authenticated
    assert auth_state.session_token == ""
    assert not download_state.has_formats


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


def test_download_accepts_the_file_name_and_the_retention(download_state, user):
    download_state.download({"format": "18", "file_name": " zoo ", "retain": "on"})
    assert download_state.download_error == ""
    (download,) = downloads.list_for_user(user)
    assert download.file_name == "zoo"
    assert download.retain is True


def test_download_rejects_a_format_that_was_not_listed(download_state, user):
    for form_data in ({}, {"format": "140"}, {"format": "best"}):
        download_state.download(form_data)
        assert download_state.download_error == state.FORMAT_ERROR
        assert download_state.confirmation == ""
    assert downloads.list_for_user(user) == []
    downloads.start.assert_not_called()


def test_download_rejects_an_invalid_file_name(download_state, user):
    download_state.download({"format": "18", "file_name": "a" * 151})
    assert "file name" in download_state.download_error
    assert download_state.confirmation == ""
    assert downloads.list_for_user(user) == []
    downloads.start.assert_not_called()


def test_download_signs_out_when_the_session_expired(auth_state, download_state, user):
    _expire_sessions()
    download_state.download({"format": "18"})
    assert not auth_state.is_authenticated
    assert download_state.confirmation == ""
    assert not download_state.has_formats
    assert downloads.list_for_user(user) == []
    downloads.start.assert_not_called()


def test_download_starts_the_download_of_the_analyzed_url(download_state, user):
    download_state.download_error = "error"
    download_state.download({"format": "18"})
    (download,) = downloads.list_for_user(user)
    assert download.url == ANALYSIS.url
    assert download.kind == ANALYSIS.kind
    assert download.format_id == "18"
    assert download.title == ANALYSIS.title
    assert download.file_name == ""
    assert download.retain is False
    assert download.status == downloads.STATUS_QUEUED
    downloads.start.assert_called_once_with(download.id)
    assert download_state.confirmation == state.DOWNLOAD_STARTED + ANALYSIS.title
    assert download_state.download_error == ""
    assert download_state.has_formats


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


def test_logout_forgets_the_analysis(auth_state, download_state):
    download_state.confirmation = "started"
    auth_state.logout()
    assert not auth_state.is_authenticated
    assert auth_state.session_token == ""
    assert download_state.analyzed_url == ""
    assert download_state.confirmation == ""
    assert not download_state.has_formats


def test_logout_without_a_session(auth_state):
    auth_state.logout()
    assert not auth_state.is_authenticated


def test_session_cookie_options():
    cookie = AuthState.get_fields()["session_token"].default
    assert cookie.name == state.SESSION_COOKIE_NAME
    assert cookie.max_age == auth.SESSION_TTL_SECONDS
    assert cookie.same_site == "strict"
