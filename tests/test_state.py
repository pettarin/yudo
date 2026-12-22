"""Tests for the state of the Web application.

:copyright: Copyright (C) 2026 Alberto Pettarin
:license: GNU General Public License v3.0 (see the LICENSE file for details)
"""

import pytest
from reflex.istate.data import RouterData

from tests.conftest import TEST_PASSWORD, TEST_URL, TEST_USERNAME
from yudo import api, auth, db, downloads, state, ytdlp
from yudo.state import AuthState, DownloadState, HistoryState

ANALYSIS = ytdlp.Analysis(
    audio_formats=[
        ytdlp.Format(
            audio_codec="mp4a",
            bitrate_kbps=None,
            ext="m4a",
            fps=None,
            has_audio=True,
            id=format_id,
            label=f"label of {format_id}",
            note="",
            resolution="",
            sample_rate_hz=None,
            size_bytes=None,
            video_codec="",
        )
        for format_id in ("140", "139")
    ],
    duration_seconds=19,
    title="Me at the zoo",
    url=TEST_URL,
    video_formats=[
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
)
BACKEND_URL = "http://localhost:8000/"


@pytest.fixture
def auth_state() -> AuthState:
    """Create the state of a client that is not authenticated."""
    return AuthState(_reflex_internal_init=True)


@pytest.fixture
def download_state(auth_state, user, mocker) -> DownloadState:
    """Create the state of a client that is authenticated, typed a URL, and analyzed it."""
    auth_state.session_token = auth.create_session(user)
    auth_state.username = user
    mocker.patch.object(downloads, "start")
    download_state = auth_state.substates[DownloadState.get_name()]
    download_state.analyzed_title = ANALYSIS.title
    download_state.analyzed_url = ANALYSIS.url
    download_state.audio_formats = ANALYSIS.audio_formats
    download_state.url = TEST_URL
    download_state.video_formats = ANALYSIS.video_formats
    return download_state


@pytest.fixture
def history_state(auth_state, user) -> HistoryState:
    """Create the state of a client that is authenticated, and shows the history."""
    auth_state.session_token = auth.create_session(user)
    auth_state.username = user
    history_state = auth_state.substates[HistoryState.get_name()]
    history_state.router = _router(state.HISTORY_ROUTE)
    return history_state


async def _analyze(download_state: DownloadState) -> list[bool]:
    """Run an analysis, and return whether it was shown as running at every update."""
    return [download_state.is_analyzing async for _ in download_state.analyze()]


def _arguments(event) -> str:
    """Get the values of the arguments of an event for the browser, as JavaScript code."""
    return " ".join(str(value) for _, value in event.args)


def _complete_download(username: str) -> downloads.Download:
    """Create a completed download of a user."""
    (download,) = _create_downloads(username, 1)
    with db.connect() as connection:
        connection.execute(
            "UPDATE downloads SET status = ?, file_name = 'zoo.mp4' WHERE id = ?",
            (downloads.STATUS_COMPLETED, download.id),
        )
    return download


def _create_downloads(username: str, count: int) -> list[downloads.Download]:
    """Create some downloads of a user, and return them from the most recent."""
    created = [downloads.create(username, TEST_URL, ytdlp.KIND_VIDEO, "18") for _ in range(count)]
    return created[::-1]


def _expire_sessions() -> None:
    with db.connect() as connection:
        connection.execute("UPDATE sessions SET expires_at = 0")


def _router(path: str, backend_url: str = BACKEND_URL) -> RouterData:
    """Describe the page that a client shows, and how the client reaches the backend."""
    return RouterData.from_router_data(
        {"asPath": path, "backend_url": backend_url, "pathname": path}
    )


async def test_analyze_clears_the_previous_analysis(download_state, mocker):
    download_state.confirmation = "started"
    download_state.download_error = "error"
    mocker.patch.object(ytdlp, "analyze", side_effect=ytdlp.YtdlpError("Unsupported URL"))
    await _analyze(download_state)
    assert download_state.request_error == "Unsupported URL"
    assert download_state.analyzed_title == ""
    assert download_state.analyzed_url == ""
    assert download_state.audio_formats == []
    assert download_state.confirmation == ""
    assert download_state.download_error == ""
    assert download_state.video_formats == []
    assert not download_state.has_formats
    assert not download_state.is_analyzing
    # the URL stays, to fix it
    assert download_state.url == TEST_URL


async def test_analyze_lists_the_formats_of_the_two_kinds(download_state, mocker):
    download_state.request_error = "error"
    download_state.audio_formats = []
    download_state.video_formats = []
    analyze = mocker.patch.object(ytdlp, "analyze", return_value=ANALYSIS)
    assert await _analyze(download_state) == [True]
    analyze.assert_called_once_with(TEST_URL)
    assert download_state.request_error == ""
    assert download_state.analyzed_title == ANALYSIS.title
    assert download_state.analyzed_url == ANALYSIS.url
    assert download_state.audio_formats == ANALYSIS.audio_formats
    assert download_state.video_formats == ANALYSIS.video_formats
    assert download_state.has_formats
    assert not download_state.is_analyzing
    assert download_state.url == TEST_URL


@pytest.mark.parametrize("url", ["", "not a URL"])
async def test_analyze_rejects_an_invalid_url(download_state, fake_ytdlp, url):
    download_state.url = url
    await _analyze(download_state)
    assert download_state.request_error != ""
    assert not download_state.has_formats
    assert not download_state.is_analyzing
    assert fake_ytdlp.calls == []


async def test_analyze_signs_out_when_the_session_expired(auth_state, download_state, mocker):
    analyze = mocker.patch.object(ytdlp, "analyze", return_value=ANALYSIS)
    _expire_sessions()
    assert await _analyze(download_state) == []
    analyze.assert_not_called()
    assert not auth_state.is_authenticated
    assert auth_state.session_token == ""
    assert not download_state.has_formats
    assert download_state.url == ""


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


def test_download_accepts_the_file_name_and_the_retention_of_the_request(download_state, user):
    download_state.file_name = " zoo "
    download_state.retain = True
    download_state.download({"format": "18"})
    assert download_state.download_error == ""
    (download,) = downloads.list_for_user(user)
    assert download.file_name == "zoo"
    assert download.retain is True


def test_download_file_does_not_ask_for_a_file_that_was_deleted(history_state, user):
    download = _complete_download(user)
    history_state.load()
    with db.connect() as connection:
        connection.execute("UPDATE downloads SET status = ?", (downloads.STATUS_EXPIRED,))
    assert history_state.download_file(download.id) is None
    assert history_state.entries[0].status == downloads.STATUS_EXPIRED


def test_download_file_does_not_ask_for_the_file_of_another_user(history_state, user):
    auth.create_user("other", "secret")
    download = _complete_download("other")
    assert history_state.download_file(download.id) is None
    assert history_state.download_file(42) is None


def test_download_file_makes_the_browser_ask_the_backend_for_the_file(history_state, user):
    download = _complete_download(user)
    event = history_state.download_file(download.id)
    assert event.handler.fn.__qualname__ == "_download"
    assert f'"http://localhost:8000{api.get_file_route(download.id)}"' in _arguments(event)


def test_download_file_signs_out_when_the_session_expired(auth_state, history_state, user):
    download = _complete_download(user)
    history_state.load()
    _expire_sessions()
    assert history_state.download_file(download.id) is None
    assert not auth_state.is_authenticated
    assert history_state.entries == []


def test_download_file_without_the_url_of_the_backend(history_state, user):
    download = _complete_download(user)
    history_state.router = _router(state.HISTORY_ROUTE, backend_url="")
    event = history_state.download_file(download.id)
    assert f'"{api.get_file_route(download.id)}"' in _arguments(event)


def test_download_rejects_a_format_that_was_not_listed(download_state, user):
    for form_data in ({}, {"format": "251"}, {"format": "best"}):
        download_state.download(form_data)
        assert download_state.download_error == state.FORMAT_ERROR
        assert download_state.confirmation == ""
        # the form stays, to choose a format
        assert download_state.has_formats
    assert downloads.list_for_user(user) == []
    downloads.start.assert_not_called()


def test_download_rejects_an_invalid_file_name(download_state, user):
    download_state.file_name = "a" * 151
    download_state.download({"format": "18"})
    assert "file name" in download_state.download_error
    assert download_state.confirmation == ""
    # the forms stay, to fix the file name
    assert download_state.analyzed_url == ANALYSIS.url
    assert download_state.file_name == "a" * 151
    assert download_state.has_formats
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


def test_download_confirms_a_video_without_title_by_its_url(download_state, user):
    download_state.analyzed_title = ""
    download_state.download({"format": "18"})
    assert download_state.confirmation == (
        f"Download of {TEST_URL} started in background. Check the History page for its progress."
    )


def test_download_forgets_the_analysis_and_clears_the_request(download_state, user):
    download_state.file_name = "zoo"
    download_state.quick_video_quality = "720p"
    download_state.retain = True
    download_state.download({"format": "18"})
    assert download_state.analyzed_title == ""
    assert download_state.analyzed_url == ""
    assert download_state.audio_formats == []
    assert download_state.video_formats == []
    assert download_state.file_name == ""
    assert download_state.retain is False
    assert download_state.url == ""
    # the quick options stay, for the next quick download
    assert download_state.quick_video_quality == "720p"
    # the download form is hidden: another download needs another analysis
    assert not download_state.has_formats
    download_state.download({"format": "18"})
    assert download_state.download_error == state.FORMAT_ERROR
    assert len(downloads.list_for_user(user)) == 1


def test_download_starts_the_download_of_the_analyzed_url(download_state, user):
    download_state.download_error = "error"
    download_state.quick_video_codec = "h264"
    download_state.url = "https://example.com/typed-after-the-analysis"
    download_state.download({"format": "18"})
    (download,) = downloads.list_for_user(user)
    assert download.url == ANALYSIS.url
    assert download.kind == ytdlp.KIND_VIDEO
    assert download.format_id == "18"
    # the format is downloaded as it is, whatever the quick options
    assert (download.codec, download.format, download.quality) == ("", "", "")
    assert download.title == ANALYSIS.title
    assert download.file_name == ""
    assert download.retain is False
    assert download.status == downloads.STATUS_QUEUED
    downloads.start.assert_called_once_with(download.id)
    assert download_state.confirmation == (
        f"Download of 'Me at the zoo' ({TEST_URL}) started in background. "
        "Check the History page for its progress."
    )
    assert download_state.download_error == ""


@pytest.mark.parametrize(
    ("format_id", "kind"), [("140", ytdlp.KIND_AUDIO), ("137", ytdlp.KIND_VIDEO)]
)
def test_download_tells_the_kind_from_the_format(download_state, user, format_id, kind):
    download_state.download({"format": format_id})
    (download,) = downloads.list_for_user(user)
    assert download.format_id == format_id
    assert download.kind == kind
    assert download_state.download_error == ""


@pytest.mark.parametrize("kind", [ytdlp.KIND_AUDIO, ytdlp.KIND_VIDEO])
def test_has_formats_with_the_formats_of_one_kind_only(download_state, kind):
    if kind == ytdlp.KIND_AUDIO:
        download_state.video_formats = []
    else:
        download_state.audio_formats = []
    assert download_state.has_formats


@pytest.mark.parametrize(
    ("values", "message"),
    [
        ({"url": ""}, "URL"),
        ({"url": "not a URL"}, "URL"),
        ({"file_name": "a" * 151}, "file name"),
        ({"quick_kind": "both"}, "kind"),
        ({"quick_video_codec": "mpeg2"}, "codec"),
        ({"quick_video_format": "avi"}, "format"),
        ({"quick_video_quality": "4k"}, "quality"),
        ({"quick_kind": ytdlp.KIND_AUDIO, "quick_audio_format": "mkv"}, "format"),
        ({"quick_kind": ytdlp.KIND_AUDIO, "quick_audio_quality": "720p"}, "quality"),
    ],
)
def test_quick_download_rejects_invalid_values(download_state, user, values, message):
    download_state.confirmation = "started"
    for name, value in values.items():
        setattr(download_state, name, value)
    download_state.quick_download()
    assert message in download_state.request_error
    assert download_state.confirmation == ""
    # the request stays, to fix it
    assert download_state.url == values.get("url", TEST_URL)
    assert downloads.list_for_user(user) == []
    downloads.start.assert_not_called()


def test_quick_download_signs_out_when_the_session_expired(auth_state, download_state, user):
    _expire_sessions()
    download_state.quick_download()
    assert not auth_state.is_authenticated
    assert download_state.confirmation == ""
    assert download_state.url == ""
    assert downloads.list_for_user(user) == []
    downloads.start.assert_not_called()


def test_quick_download_starts_the_download_of_the_audio(download_state, user):
    download_state.quick_audio_format = "mp3"
    download_state.quick_audio_quality = "128k"
    download_state.quick_kind = ytdlp.KIND_AUDIO
    # the options of a video do not matter for an audio, which has no codec to prefer
    download_state.quick_video_codec = "h264"
    download_state.quick_video_format = "mkv"
    download_state.quick_video_quality = "720p"
    download_state.quick_download()
    (download,) = downloads.list_for_user(user)
    assert download.kind == ytdlp.KIND_AUDIO
    assert (download.codec, download.format, download.quality) == ("auto", "mp3", "128k")
    assert download.format_id == ""
    downloads.start.assert_called_once_with(download.id)
    assert download_state.request_error == ""


def test_quick_download_starts_the_download_of_the_video(download_state, user):
    download_state.download_error = "error"
    download_state.file_name = " zoo "
    download_state.quick_audio_format = "mp3"
    download_state.quick_audio_quality = "128k"
    download_state.quick_video_codec = "h264"
    download_state.quick_video_format = "mp4"
    download_state.quick_video_quality = "720p"
    download_state.request_error = "error"
    download_state.retain = True
    download_state.url = f" {TEST_URL} "
    download_state.quick_download()
    (download,) = downloads.list_for_user(user)
    assert download.url == TEST_URL
    assert download.kind == ytdlp.KIND_VIDEO
    assert (download.codec, download.format, download.quality) == ("h264", "mp4", "720p")
    assert download.format_id == ""
    assert download.file_name == "zoo"
    assert download.retain is True
    assert download.status == downloads.STATUS_QUEUED
    downloads.start.assert_called_once_with(download.id)
    # the title is unknown, without an analysis
    assert download_state.confirmation == (
        f"Download of {TEST_URL} started in background. Check the History page for its progress."
    )
    assert download_state.download_error == ""
    assert download_state.request_error == ""
    # the request is cleared, and the analysis of the previous one forgotten
    assert download_state.file_name == ""
    assert download_state.retain is False
    assert download_state.url == ""
    assert not download_state.has_formats
    # the quick options stay, for the next quick download
    assert download_state.quick_video_codec == "h264"
    assert download_state.quick_video_format == "mp4"
    assert download_state.quick_video_quality == "720p"


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("file_name", "zoo"),
        ("quick_audio_format", "mp3"),
        ("quick_audio_quality", "128k"),
        ("quick_kind", ytdlp.KIND_AUDIO),
        ("quick_video_codec", "h264"),
        ("quick_video_format", "mp4"),
        ("quick_video_quality", "720p"),
        ("retain", True),
        ("url", "https://example.com/other"),
    ],
)
def test_set_keeps_what_the_user_enters_in_the_request_form(download_state, name, value):
    assert getattr(download_state, name) != value
    getattr(download_state, f"set_{name}")(value)
    assert getattr(download_state, name) == value


def test_load_schedules_a_refresh(history_state, user):
    script = _arguments(history_state.load())
    assert len(history_state._poll_id) == 16
    assert history_state._poll_id in script
    assert "setTimeout" in script
    assert str(state.HISTORY_REFRESH_SECONDS * 1000) in script
    assert "history_state.refresh" in script


def test_load_shows_the_most_recent_downloads(history_state, user):
    created = _create_downloads(user, state.HISTORY_PAGE_SIZE + 1)
    history_state.offset = state.HISTORY_PAGE_SIZE
    assert history_state.load() is not None
    assert history_state.entries == created[: state.HISTORY_PAGE_SIZE]
    assert history_state.offset == 0
    assert history_state.total == state.HISTORY_PAGE_SIZE + 1
    assert history_state.has_entries
    assert history_state.has_next_page
    assert not history_state.has_previous_page
    assert history_state.page_label == "1-20 of 21"


def test_load_shows_the_downloads_of_the_user_only(history_state, user):
    auth.create_user("other", "secret")
    downloads.create("other", TEST_URL, ytdlp.KIND_VIDEO, "18")
    (own,) = _create_downloads(user, 1)
    history_state.load()
    assert history_state.entries == [own]
    assert history_state.total == 1


def test_load_signs_out_when_the_session_expired(auth_state, download_state, history_state, user):
    _create_downloads(user, 1)
    history_state.load()
    _expire_sessions()
    assert history_state.load() is None
    assert not auth_state.is_authenticated
    assert auth_state.session_token == ""
    assert history_state.entries == []
    assert history_state.total == 0
    assert history_state._poll_id == ""
    assert not download_state.has_formats


def test_load_stops_the_refreshes_scheduled_before(history_state, user):
    history_state.load()
    poll_id = history_state._poll_id
    history_state.load()
    assert history_state._poll_id != poll_id
    assert history_state.refresh(poll_id) is None


def test_load_without_downloads(history_state, user):
    assert history_state.load() is not None
    assert history_state.entries == []
    assert history_state.total == 0
    assert not history_state.has_entries
    assert not history_state.has_next_page
    assert not history_state.has_previous_page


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


def test_logout_forgets_the_analysis_and_the_request(auth_state, download_state):
    download_state.confirmation = "started"
    download_state.file_name = "zoo"
    download_state.quick_kind = ytdlp.KIND_AUDIO
    download_state.retain = True
    auth_state.logout()
    assert not auth_state.is_authenticated
    assert auth_state.session_token == ""
    assert download_state.analyzed_url == ""
    assert download_state.confirmation == ""
    assert download_state.file_name == ""
    assert download_state.quick_kind == ytdlp.KIND_VIDEO
    assert download_state.retain is False
    assert download_state.url == ""
    assert not download_state.has_formats


def test_logout_forgets_the_history(auth_state, history_state, user):
    _create_downloads(user, state.HISTORY_PAGE_SIZE + 1)
    history_state.load()
    history_state.next_page()
    poll_id = history_state._poll_id
    auth_state.logout()
    assert not auth_state.is_authenticated
    assert history_state.entries == []
    assert history_state.offset == 0
    assert history_state.total == 0
    assert history_state.refresh(poll_id) is None


def test_logout_without_a_session(auth_state):
    auth_state.logout()
    assert not auth_state.is_authenticated


def test_next_page_shows_the_older_downloads(history_state, user):
    created = _create_downloads(user, state.HISTORY_PAGE_SIZE + 1)
    history_state.load()
    history_state.next_page()
    assert history_state.entries == created[state.HISTORY_PAGE_SIZE :]
    assert history_state.offset == state.HISTORY_PAGE_SIZE
    assert history_state.has_previous_page
    assert not history_state.has_next_page
    assert history_state.page_label == "21-21 of 21"


def test_next_page_signs_out_when_the_session_expired(auth_state, history_state, user):
    _create_downloads(user, state.HISTORY_PAGE_SIZE + 1)
    history_state.load()
    _expire_sessions()
    history_state.next_page()
    assert not auth_state.is_authenticated
    assert history_state.entries == []
    assert history_state.offset == 0


def test_next_page_stays_on_the_last_page(history_state, user):
    created = _create_downloads(user, state.HISTORY_PAGE_SIZE)
    history_state.load()
    history_state.next_page()
    assert history_state.entries == created
    assert history_state.offset == 0


def test_previous_page_shows_the_more_recent_downloads(history_state, user):
    created = _create_downloads(user, state.HISTORY_PAGE_SIZE + 1)
    history_state.load()
    history_state.next_page()
    history_state.previous_page()
    assert history_state.entries == created[: state.HISTORY_PAGE_SIZE]
    assert history_state.offset == 0


def test_previous_page_stays_on_the_first_page(history_state, user):
    created = _create_downloads(user, 2)
    history_state.load()
    history_state.previous_page()
    assert history_state.entries == created
    assert history_state.offset == 0


@pytest.mark.parametrize("path", [state.HISTORY_ROUTE, state.HISTORY_ROUTE + "/"])
def test_refresh_shows_the_changes_and_schedules_the_next_refresh(history_state, user, path):
    (download,) = _create_downloads(user, 1)
    history_state.load()
    history_state.router = _router(path)
    with db.connect() as connection:
        connection.execute("UPDATE downloads SET status = ?", (downloads.STATUS_DOWNLOADING,))
    (added,) = _create_downloads(user, 1)
    poll_id = history_state._poll_id
    script = _arguments(history_state.refresh(poll_id))
    assert history_state._poll_id == poll_id
    assert poll_id in script
    assert "history_state.refresh" in script
    assert [entry.id for entry in history_state.entries] == [added.id, download.id]
    assert history_state.entries[1].status == downloads.STATUS_DOWNLOADING
    assert history_state.total == 2


def test_refresh_shows_the_current_page(history_state, user):
    created = _create_downloads(user, state.HISTORY_PAGE_SIZE + 1)
    history_state.load()
    history_state.next_page()
    assert history_state.refresh(history_state._poll_id) is not None
    assert history_state.entries == created[state.HISTORY_PAGE_SIZE :]
    assert history_state.offset == state.HISTORY_PAGE_SIZE


def test_refresh_signs_out_when_the_session_expired(auth_state, history_state, user):
    _create_downloads(user, 1)
    history_state.load()
    _expire_sessions()
    assert history_state.refresh(history_state._poll_id) is None
    assert not auth_state.is_authenticated
    assert history_state.entries == []


def test_refresh_stops_when_the_history_was_left(history_state, user):
    history_state.load()
    _create_downloads(user, 1)
    history_state.router = _router(state.HOME_ROUTE)
    assert history_state.refresh(history_state._poll_id) is None
    assert history_state.entries == []


def test_refresh_stops_when_the_history_was_opened_again(history_state, user):
    history_state.load()
    _create_downloads(user, 1)
    assert history_state.refresh("0" * 16) is None
    assert history_state.entries == []


def test_session_cookie_options():
    cookie = AuthState.get_fields()["session_token"].default
    assert cookie.name == auth.SESSION_COOKIE_NAME
    assert cookie.max_age == auth.SESSION_TTL_SECONDS
    assert cookie.same_site == "strict"
