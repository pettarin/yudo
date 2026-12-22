"""Tests for the state of the Web application.

:copyright: Copyright (C) 2026 Alberto Pettarin
:license: GNU General Public License v3.0 (see the LICENSE file for details)
"""

import json

import pytest
from reflex.istate.data import RouterData

from tests.conftest import TEST_PASSWORD, TEST_URL, TEST_USERNAME
from yudo import api, auth, db, downloads, state, ytdlp
from yudo.state import AuthState, DownloadState, HistoryEntry, HistoryState, InfoState

ANALYSIS = ytdlp.Analysis(
    audio_formats=[
        ytdlp.Format(
            audio_codec="mp4a",
            bitrate_kbps=None,
            details=f"details of {format_id}",
            ext="m4a",
            fps=None,
            has_audio=True,
            id=format_id,
            label=f"label of {format_id}",
            note="",
            resolution="",
            sample_rate_hz=None,
            size_bytes=None,
            summary=f"summary of {format_id}",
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
            details=f"details of {format_id}",
            ext="mp4",
            fps=None,
            has_audio=False,
            id=format_id,
            label=f"label of {format_id}",
            note="",
            resolution="",
            sample_rate_hz=None,
            size_bytes=None,
            summary=f"summary of {format_id}",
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


@pytest.fixture
def info_state(auth_state, user) -> InfoState:
    """Create the state of a client that is authenticated, and shows the first download."""
    auth_state.session_token = auth.create_session(user)
    auth_state.username = user
    info_state = auth_state.substates[InfoState.get_name()]
    info_state.router = _router(f"{state.INFO_ROUTE}/1")
    return info_state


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


def _entries(created: list[downloads.Download]) -> list[HistoryEntry]:
    """Describe some downloads as the history shows them."""
    return [state._history_entry(download) for download in created]


def _delete_all_downloads() -> None:
    with db.connect() as connection:
        connection.execute("DELETE FROM downloads")


def _expire_sessions() -> None:
    with db.connect() as connection:
        connection.execute("UPDATE sessions SET expires_at = 0")


def _quick_download(requested_kind: str, **values) -> downloads.Download:
    """Create a quick download with the default options, then set some of its columns."""
    download = downloads.create_quick(
        TEST_USERNAME,
        TEST_URL,
        requested_kind,
        codec=ytdlp.DEFAULT_CODEC,
        file_name="",
        format=ytdlp.DEFAULT_FORMAT,
        quality=ytdlp.DEFAULT_QUALITY,
        retain=False,
    )
    with db.connect() as connection:
        for name, value in values.items():
            connection.execute(
                f"UPDATE downloads SET {name} = ? WHERE id = ?", (value, download.id)
            )
    return downloads.get(TEST_USERNAME, download.id)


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


def test_ask_delete_asks_to_confirm_the_deletion_of_the_download(history_state, user):
    (untitled,) = _create_downloads(user, 1)
    titled = downloads.create(user, TEST_URL, ytdlp.KIND_VIDEO, "18", title="Me at the zoo")
    history_state.load()
    assert not history_state.is_deleting
    history_state.ask_delete(titled.id)
    assert history_state.is_deleting
    assert history_state.delete_id == titled.id
    assert history_state.delete_title == "Me at the zoo"
    # a download without a title is called by its URL
    history_state.ask_delete(untitled.id)
    assert history_state.delete_id == untitled.id
    assert history_state.delete_title == TEST_URL
    # nothing was deleted yet
    assert downloads.count_for_user(user) == 2


def test_ask_delete_does_not_ask_about_a_download_that_does_not_exist(history_state, user):
    auth.create_user("other", "secret")
    other = downloads.create("other", TEST_URL, ytdlp.KIND_VIDEO, "18")
    history_state.load()
    (created,) = _create_downloads(user, 1)
    for download_id in (other.id, 42):
        history_state.ask_delete(download_id)
        assert not history_state.is_deleting
        assert history_state.delete_title == ""
    # the history is refreshed instead
    assert history_state.entries == _entries([created])


def test_ask_delete_signs_out_when_the_session_expired(auth_state, history_state, user):
    (download,) = _create_downloads(user, 1)
    history_state.load()
    _expire_sessions()
    history_state.ask_delete(download.id)
    assert not auth_state.is_authenticated
    assert not history_state.is_deleting
    assert history_state.entries == []


def test_cancel_delete_keeps_the_download(history_state, user):
    (download,) = _create_downloads(user, 1)
    history_state.load()
    history_state.ask_delete(download.id)
    history_state.cancel_delete()
    assert not history_state.is_deleting
    assert history_state.delete_id == 0
    assert history_state.delete_title == ""
    assert downloads.get(user, download.id) is not None
    # the confirmation that comes after does nothing
    history_state.confirm_delete()
    assert downloads.get(user, download.id) is not None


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


def test_confirm_delete_deletes_the_download_and_its_file(history_state, user):
    kept, deleted = _create_downloads(user, 2)
    directory = downloads.get_download_dir(deleted.id)
    directory.mkdir(parents=True)
    (directory / "zoo.mp4").write_bytes(b"media")
    history_state.load()
    history_state.ask_delete(deleted.id)
    history_state.confirm_delete()
    assert not history_state.is_deleting
    assert history_state.delete_title == ""
    assert downloads.get(user, deleted.id) is None
    assert not directory.exists()
    assert history_state.entries == _entries([kept])
    assert history_state.total == 1


def test_confirm_delete_shows_the_last_page_that_has_downloads(history_state, user):
    created = _create_downloads(user, state.HISTORY_PAGE_SIZE + 1)
    history_state.load()
    history_state.next_page()
    history_state.ask_delete(created[-1].id)
    history_state.confirm_delete()
    assert history_state.offset == 0
    assert history_state.entries == _entries(created[:-1])
    assert history_state.page_label == "1-20 of 20"
    # and nothing, once the last download is deleted
    for download in created[:-1]:
        history_state.ask_delete(download.id)
        history_state.confirm_delete()
    assert history_state.offset == 0
    assert history_state.entries == []
    assert not history_state.has_entries


def test_confirm_delete_signs_out_when_the_session_expired(auth_state, history_state, user):
    (download,) = _create_downloads(user, 1)
    history_state.load()
    history_state.ask_delete(download.id)
    _expire_sessions()
    history_state.confirm_delete()
    assert not auth_state.is_authenticated
    assert not history_state.is_deleting
    with db.connect() as connection:
        assert connection.execute("SELECT COUNT(*) FROM downloads").fetchone() == (1,)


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


def test_delete_selected_deletes_the_selected_downloads_and_their_files(history_state, user):
    kept, second, first = _create_downloads(user, 3)
    directories = [downloads.get_download_dir(download.id) for download in (first, second, kept)]
    for directory in directories:
        directory.mkdir(parents=True)
        (directory / "zoo.mp4").write_bytes(b"media")
    with db.connect() as connection:
        # deleting a running download stops it
        connection.execute(
            "UPDATE downloads SET status = ? WHERE id = ?",
            (downloads.STATUS_DOWNLOADING, second.id),
        )
    history_state.load()
    history_state.select(first.id, True)
    history_state.select(second.id, True)
    history_state.delete_selected()
    assert [directory.exists() for directory in directories] == [False, False, True]
    assert history_state.entries == _entries([kept])
    assert history_state.total == 1
    assert history_state.selected_ids == []
    assert not history_state.has_selection
    assert not history_state.is_deleting


def test_delete_selected_deletes_the_whole_page_and_shows_the_previous_one(history_state, user):
    created = _create_downloads(user, state.HISTORY_PAGE_SIZE + 2)
    history_state.load()
    history_state.next_page()
    history_state.select_all(True)
    history_state.delete_selected()
    assert history_state.offset == 0
    assert history_state.entries == _entries(created[: state.HISTORY_PAGE_SIZE])
    assert history_state.total == state.HISTORY_PAGE_SIZE
    assert not history_state.has_selection


def test_delete_selected_does_not_delete_the_downloads_of_another_user(history_state, user):
    (own,) = _create_downloads(user, 1)
    auth.create_user("other", "secret")
    other = downloads.create("other", TEST_URL, ytdlp.KIND_VIDEO, "18")
    history_state.load()
    # as a forged event could ask
    history_state.selected_ids = [own.id, other.id]
    history_state.delete_selected()
    assert downloads.get("other", other.id) is not None
    assert downloads.get(user, own.id) is None


def test_delete_selected_signs_out_when_the_session_expired(auth_state, history_state, user):
    (download,) = _create_downloads(user, 1)
    history_state.load()
    history_state.select(download.id, True)
    _expire_sessions()
    history_state.delete_selected()
    assert not auth_state.is_authenticated
    assert history_state.selected_ids == []
    with db.connect() as connection:
        assert connection.execute("SELECT COUNT(*) FROM downloads").fetchone() == (1,)


def test_delete_selected_without_a_selection_deletes_nothing(history_state, user):
    created = _create_downloads(user, 2)
    history_state.load()
    history_state.delete_selected()
    assert history_state.entries == _entries(created)
    assert history_state.total == 2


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


def test_download_selected_keeps_the_selection_and_shows_the_changes(history_state, user):
    download = _complete_download(user)
    history_state.load()
    history_state.select(download.id, True)
    assert history_state.has_selected_files
    with db.connect() as connection:
        connection.execute("UPDATE downloads SET status = ?", (downloads.STATUS_EXPIRED,))
    # the file was deleted meanwhile
    assert history_state.download_selected() is None
    assert history_state.selected_ids == [download.id]
    assert history_state.entries[0].status == downloads.STATUS_EXPIRED
    assert not history_state.has_selected_files
    assert history_state.has_selection


def test_download_selected_makes_the_browser_ask_for_the_files_that_exist(history_state, user):
    first = _complete_download(user)
    (queued,) = _create_downloads(user, 1)
    second = _complete_download(user)
    not_selected = _complete_download(user)
    history_state.load()
    assert not history_state.has_selected_files
    history_state.select(queued.id, True)
    # a download that did not complete has no file
    assert not history_state.has_selected_files
    assert history_state.download_selected() is None
    history_state.select(second.id, True)
    history_state.select(first.id, True)
    assert history_state.has_selected_files
    script = _arguments(history_state.download_selected()).replace('\\"', '"')
    # every file is opened in a hidden frame of its own, so that none stops another
    urls = [
        f"http://localhost:8000{api.get_file_route(download.id)}" for download in (first, second)
    ]
    assert json.dumps(urls) in script
    assert script.count("http://localhost:8000") == 2
    assert "createElement('iframe')" in script
    assert "frame.style.display = 'none'" in script
    assert f"frame.remove(), {state.SAVE_FRAME_SECONDS * 1000}" in script
    assert history_state.selected_ids == [first.id, queued.id, second.id]
    assert downloads.get(user, not_selected.id) is not None


def test_download_selected_signs_out_when_the_session_expired(auth_state, history_state, user):
    download = _complete_download(user)
    history_state.load()
    history_state.select(download.id, True)
    _expire_sessions()
    assert history_state.download_selected() is None
    assert not auth_state.is_authenticated
    assert history_state.selected_ids == []


def test_download_selected_skips_the_downloads_of_another_user(history_state, user):
    own = _complete_download(user)
    auth.create_user("other", "secret")
    other = _complete_download("other")
    history_state.load()
    # as a forged event could ask
    history_state.selected_ids = [own.id, other.id, 42]
    script = _arguments(history_state.download_selected()).replace('\\"', '"')
    assert json.dumps([f"http://localhost:8000{api.get_file_route(own.id)}"]) in script
    assert api.get_file_route(other.id) not in script
    assert history_state.selected_ids == [own.id]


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


@pytest.mark.parametrize(
    ("seconds", "expected"),
    [
        (None, ""),
        (0, "0s"),
        (45, "45s"),
        (60, "1m 00s"),
        (65, "1m 05s"),
        (3599, "59m 59s"),
        (3600, "1h 00m"),
        (7385, "2h 03m"),
    ],
)
def test_duration_label(seconds, expected):
    assert state._duration_label(seconds) == expected


def test_forget_confirmation_forgets_the_confirmation_only(download_state):
    download_state.confirmation = "started"
    download_state.download_error = "download error"
    download_state.request_error = "request error"
    download_state.url = TEST_URL
    download_state.forget_confirmation()
    assert download_state.confirmation == ""
    assert download_state.download_error == "download error"
    assert download_state.request_error == "request error"
    assert download_state.url == TEST_URL


@pytest.mark.parametrize("kind", [ytdlp.KIND_AUDIO, ytdlp.KIND_VIDEO])
def test_has_formats_with_the_formats_of_one_kind_only(download_state, kind):
    if kind == ytdlp.KIND_AUDIO:
        download_state.video_formats = []
    else:
        download_state.audio_formats = []
    assert download_state.has_formats


def test_history_entry_describes_a_download_of_an_analyzed_format(user):
    download = downloads.create(user, TEST_URL, ytdlp.KIND_VIDEO, "137", file_name="zoo")
    assert state._history_entry(download) == HistoryEntry(
        can_retain=True,
        codec="",
        completed_at=None,
        created_at=download.created_at,
        error="",
        eta="",
        expires_at=None,
        file_name="zoo",
        format="ID 137",
        id=download.id,
        is_selected=False,
        kind="Video",
        progress=0,
        progress_label="",
        quality="",
        retain=False,
        short_title=TEST_URL,
        size="",
        speed="",
        started_at=None,
        status=downloads.STATUS_QUEUED,
        # the title is unknown
        title=TEST_URL,
        url=TEST_URL,
    )


def test_history_entry_describes_a_quick_download_of_the_audio(user):
    entry = state._history_entry(_quick_download(ytdlp.KIND_AUDIO, format="mp3", quality="128k"))
    assert (entry.kind, entry.codec, entry.format, entry.quality) == (
        "Audio",
        "",
        "MP3",
        "128 kbps",
    )


def test_history_entry_describes_a_quick_download_of_the_video(user):
    entry = state._history_entry(
        _quick_download(ytdlp.KIND_VIDEO, codec="h264", format="mkv", quality="720p")
    )
    assert (entry.kind, entry.codec, entry.format, entry.quality) == (
        "Video",
        "H.264",
        "MKV",
        "720p",
    )


@pytest.mark.parametrize(
    ("title", "expected"),
    [
        ("", TEST_URL),
        ("Me at the zoo", "Me at the zoo"),
        ("t" * state.HISTORY_TITLE_LENGTH, "t" * state.HISTORY_TITLE_LENGTH),
        ("t" * (state.HISTORY_TITLE_LENGTH + 1), "t" * state.HISTORY_TITLE_LENGTH + "..."),
        ("0123456789" * 20, "0123456789" * 8 + "..."),
    ],
)
def test_history_entry_cuts_a_long_title_for_the_history_only(user, title, expected):
    assert state.HISTORY_TITLE_LENGTH == 80
    entry = state._history_entry(_quick_download(ytdlp.KIND_VIDEO, title=title))
    assert entry.short_title == expected
    assert entry.title == (title or TEST_URL)


def test_history_entry_cuts_a_long_url_without_a_title(user):
    url = TEST_URL + "&list=" + "x" * state.HISTORY_TITLE_LENGTH
    entry = state._history_entry(_quick_download(ytdlp.KIND_VIDEO, url=url))
    assert entry.short_title == url[: state.HISTORY_TITLE_LENGTH] + "..."
    assert entry.title == entry.url == url


@pytest.mark.parametrize("kind", [ytdlp.KIND_AUDIO, ytdlp.KIND_VIDEO, "other"])
def test_history_entry_shows_the_options_without_a_label_as_they_are(user, kind):
    download = _quick_download(
        ytdlp.KIND_VIDEO, codec="codec", format="format", kind=kind, quality="quality"
    )
    entry = state._history_entry(download)
    assert entry.format == "format"
    assert entry.quality == "quality"
    assert entry.codec == ("" if kind == ytdlp.KIND_AUDIO else "codec")
    assert entry.kind == {ytdlp.KIND_AUDIO: "Audio", ytdlp.KIND_VIDEO: "Video"}.get(kind, kind)


def test_history_entry_shows_the_progress_of_a_running_download(user):
    download = _quick_download(
        ytdlp.KIND_VIDEO,
        eta_seconds=65,
        progress_percent=42,
        speed_bytes_per_second=1_600_000,
        started_at=1,
        status=downloads.STATUS_DOWNLOADING,
    )
    entry = state._history_entry(download)
    assert (entry.progress, entry.progress_label) == (42, "42%")
    assert (entry.speed, entry.eta) == ("1.6 MB/s", "1m 05s")
    assert entry.started_at == 1
    # nothing is known yet
    unknown = state._history_entry(
        _quick_download(ytdlp.KIND_VIDEO, status=downloads.STATUS_DOWNLOADING)
    )
    assert (unknown.progress, unknown.progress_label) == (0, "")
    assert (unknown.speed, unknown.eta) == ("", "")
    # the download did not start at all
    started = state._history_entry(
        _quick_download(ytdlp.KIND_VIDEO, progress_percent=0, status=downloads.STATUS_DOWNLOADING)
    )
    assert (started.progress, started.progress_label) == (0, "0%")


def test_history_entry_shows_the_size_and_the_title_of_a_completed_download(user):
    download = _quick_download(
        ytdlp.KIND_VIDEO,
        completed_at=3,
        eta_seconds=7,
        expires_at=4,
        file_name="zoo.mp4",
        file_size=3_100_000,
        progress_percent=100,
        speed_bytes_per_second=1000,
        status=downloads.STATUS_COMPLETED,
        title="Me at the zoo",
    )
    entry = state._history_entry(download)
    assert entry.title == "Me at the zoo"
    assert entry.size == "3.1 MB"
    assert (entry.completed_at, entry.expires_at) == (3, 4)
    assert (entry.progress, entry.progress_label) == (100, "100%")
    # a download that is not running has no speed, and no time left
    assert (entry.speed, entry.eta) == ("", "")


@pytest.mark.parametrize(
    ("status", "expected"),
    [
        (downloads.STATUS_COMPLETED, True),
        (downloads.STATUS_DOWNLOADING, True),
        (downloads.STATUS_EXPIRED, False),
        (downloads.STATUS_FAILED, False),
        (downloads.STATUS_QUEUED, True),
    ],
)
def test_history_entry_tells_whether_the_retention_can_be_changed(user, status, expected):
    entry = state._history_entry(_quick_download(ytdlp.KIND_VIDEO, status=status))
    assert entry.can_retain is expected


def test_history_set_retain_changes_the_retention_and_shows_it(history_state, user):
    download = _complete_download(user)
    history_state.load()
    assert history_state.entries[0].retain is False
    history_state.set_retain(download.id, True)
    assert downloads.get(user, download.id).retain is True
    assert history_state.entries[0].retain is True
    assert history_state.entries[0].expires_at is None
    history_state.set_retain(download.id, False)
    assert downloads.get(user, download.id).retain is False
    assert history_state.entries[0].retain is False
    # the file is deleted 1 hour after the change
    assert history_state.entries[0].expires_at is not None


def test_history_set_retain_ignores_a_download_that_cannot_be_changed(history_state, user):
    (own,) = _create_downloads(user, 1)
    auth.create_user("other", "secret")
    other = _complete_download("other")
    history_state.load()
    # the download failed meanwhile: the history shows it
    with db.connect() as connection:
        connection.execute(
            "UPDATE downloads SET status = ? WHERE id = ?", (downloads.STATUS_FAILED, own.id)
        )
    history_state.set_retain(own.id, True)
    assert downloads.get(user, own.id).retain is False
    assert history_state.entries[0].status == downloads.STATUS_FAILED
    assert history_state.entries[0].can_retain is False
    for download_id in (other.id, 42):
        history_state.set_retain(download_id, True)
    assert downloads.get("other", other.id).retain is False


def test_history_set_retain_signs_out_when_the_session_expired(auth_state, history_state, user):
    download = _complete_download(user)
    history_state.load()
    _expire_sessions()
    history_state.set_retain(download.id, True)
    assert not auth_state.is_authenticated
    assert history_state.entries == []
    with db.connect() as connection:
        assert connection.execute("SELECT retain FROM downloads").fetchone() == (0,)


def test_info_delete_deletes_the_download_and_opens_the_history(info_state, user):
    (download,) = _create_downloads(user, 1)
    directory = downloads.get_download_dir(download.id)
    directory.mkdir(parents=True)
    (directory / "zoo.mp4").write_bytes(b"media")
    info_state.load()
    event = info_state.delete()
    assert event.handler.fn.__qualname__ == "_redirect"
    assert f'"{state.HISTORY_ROUTE}"' in _arguments(event)
    assert downloads.get(user, download.id) is None
    assert not directory.exists()
    assert info_state.entries == []


def test_info_delete_does_nothing_on_another_page(info_state, user):
    (download,) = _create_downloads(user, 1)
    info_state.router = _router(state.HISTORY_ROUTE)
    assert info_state.delete() is not None
    assert downloads.get(user, download.id) is not None


def test_info_delete_signs_out_when_the_session_expired(auth_state, info_state, user):
    _create_downloads(user, 1)
    info_state.load()
    _expire_sessions()
    assert info_state.delete() is None
    assert not auth_state.is_authenticated
    assert info_state.entries == []
    with db.connect() as connection:
        assert connection.execute("SELECT COUNT(*) FROM downloads").fetchone() == (1,)


@pytest.mark.parametrize(
    "path",
    [
        f"{state.INFO_ROUTE}/2",
        f"{state.INFO_ROUTE}/42",
        f"{state.INFO_ROUTE}/first",
        f"{state.INFO_ROUTE}/-1",
        state.INFO_ROUTE,
        f"/other{state.INFO_ROUTE}/1",
    ],
)
def test_info_load_does_not_show_a_download_that_does_not_exist(info_state, user, path):
    _create_downloads(user, 1)
    auth.create_user("other", "secret")
    # the second download
    downloads.create("other", TEST_URL, ytdlp.KIND_VIDEO, "18")
    info_state.router = _router(path)
    assert not info_state.is_missing
    info_state.load()
    assert info_state.entries == []
    assert info_state.is_loaded
    assert info_state.is_missing


@pytest.mark.parametrize("path", [f"{state.INFO_ROUTE}/1", f"{state.INFO_ROUTE}/1/"])
def test_info_load_shows_the_download_and_schedules_a_refresh(info_state, user, path):
    (download,) = _create_downloads(user, 1)
    info_state.router = _router(path)
    script = _arguments(info_state.load())
    assert info_state.entries == _entries([download])
    assert info_state.is_loaded
    assert not info_state.is_missing
    assert len(info_state._poll_id) == 16
    assert info_state._poll_id in script
    assert "setTimeout" in script
    assert str(state.HISTORY_REFRESH_SECONDS * 1000) in script
    assert "info_state.refresh" in script


def test_info_load_signs_out_when_the_session_expired(auth_state, info_state, user):
    _create_downloads(user, 1)
    info_state.load()
    _expire_sessions()
    assert info_state.load() is None
    assert not auth_state.is_authenticated
    assert info_state.entries == []
    assert not info_state.is_loaded
    assert not info_state.is_missing


def test_info_refresh_shows_the_changes_and_schedules_the_next_refresh(info_state, user):
    (download,) = _create_downloads(user, 1)
    info_state.load()
    with db.connect() as connection:
        connection.execute("UPDATE downloads SET status = ?", (downloads.STATUS_DOWNLOADING,))
    poll_id = info_state._poll_id
    script = _arguments(info_state.refresh(poll_id))
    assert info_state._poll_id == poll_id
    assert poll_id in script
    assert "info_state.refresh" in script
    assert [entry.status for entry in info_state.entries] == [downloads.STATUS_DOWNLOADING]
    # the download is deleted meanwhile, e.g. by another client
    downloads.delete(user, download.id)
    assert info_state.refresh(poll_id) is not None
    assert info_state.is_missing


def test_info_refresh_signs_out_when_the_session_expired(auth_state, info_state, user):
    _create_downloads(user, 1)
    info_state.load()
    _expire_sessions()
    assert info_state.refresh(info_state._poll_id) is None
    assert not auth_state.is_authenticated
    assert info_state.entries == []


def test_info_refresh_stops_when_the_page_was_left_or_opened_again(info_state, user):
    info_state.load()
    _create_downloads(user, 1)
    assert info_state.refresh("0" * 16) is None
    info_state.router = _router(state.HISTORY_ROUTE)
    assert info_state.refresh(info_state._poll_id) is None
    assert info_state.entries == []


def test_logout_forgets_the_download_of_the_info_page(auth_state, info_state, user):
    _create_downloads(user, 1)
    info_state.load()
    poll_id = info_state._poll_id
    auth_state.logout()
    assert info_state.entries == []
    assert not info_state.is_loaded
    assert info_state.refresh(poll_id) is None


def test_logout_forgets_the_selection(auth_state, history_state, user):
    _create_downloads(user, 2)
    history_state.load()
    history_state.select_all(True)
    auth_state.logout()
    assert history_state.selected_ids == []
    assert not history_state.has_selection
    assert not history_state.is_all_selected


def test_next_page_clears_the_selection(history_state, user):
    created = _create_downloads(user, state.HISTORY_PAGE_SIZE + 1)
    history_state.load()
    history_state.select_all(True)
    history_state.next_page()
    # only downloads that the user sees are selected
    assert history_state.selected_ids == []
    assert history_state.entries == _entries(created[state.HISTORY_PAGE_SIZE :])
    history_state.select_all(True)
    history_state.previous_page()
    assert history_state.selected_ids == []
    assert not any(entry.is_selected for entry in history_state.entries)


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


def test_refresh_keeps_the_selection_of_the_downloads_that_are_still_shown(history_state, user):
    created = _create_downloads(user, state.HISTORY_PAGE_SIZE)
    history_state.load()
    history_state.select(created[0].id, True)
    history_state.select(created[-1].id, True)
    # the oldest download moves to the next page, and another one is deleted elsewhere
    (added,) = _create_downloads(user, 1)
    downloads.delete(user, created[5].id)
    history_state.refresh(history_state._poll_id)
    assert history_state.selected_ids == [created[-1].id, created[0].id]
    assert [entry.id for entry in history_state.entries if entry.is_selected] == [
        created[0].id,
        created[-1].id,
    ]
    assert history_state.entries[0].id == added.id
    (added,) = _create_downloads(user, 1)
    history_state.refresh(history_state._poll_id)
    assert history_state.selected_ids == [created[0].id]
    # nothing is left to select
    _delete_all_downloads()
    history_state.refresh(history_state._poll_id)
    assert history_state.selected_ids == []
    assert not history_state.has_selection
    assert not history_state.is_all_selected


def test_select_all_selects_or_clears_the_downloads_of_the_page(history_state, user):
    created = _create_downloads(user, state.HISTORY_PAGE_SIZE + 1)
    history_state.load()
    assert not history_state.is_all_selected
    history_state.select_all(True)
    assert history_state.selected_ids == sorted(
        download.id for download in created[: state.HISTORY_PAGE_SIZE]
    )
    assert all(entry.is_selected for entry in history_state.entries)
    assert history_state.has_selection
    assert history_state.is_all_selected
    history_state.select_all(False)
    assert history_state.selected_ids == []
    assert not any(entry.is_selected for entry in history_state.entries)
    assert not history_state.has_selection
    assert not history_state.is_all_selected


def test_select_all_without_downloads(history_state, user):
    history_state.load()
    history_state.select_all(True)
    assert history_state.selected_ids == []
    assert not history_state.has_selection
    assert not history_state.is_all_selected


def test_select_ignores_a_download_that_is_not_shown(history_state, user):
    created = _create_downloads(user, state.HISTORY_PAGE_SIZE + 1)
    auth.create_user("other", "secret")
    other = downloads.create("other", TEST_URL, ytdlp.KIND_VIDEO, "18")
    history_state.load()
    for download_id in (created[-1].id, other.id, 42):
        history_state.select(download_id, True)
        assert history_state.selected_ids == []
    assert not history_state.has_selection


def test_select_selects_a_download_or_clears_its_selection(history_state, user):
    newer, older = _create_downloads(user, 2)
    history_state.load()
    history_state.select(newer.id, True)
    # again, as a repeated event does
    history_state.select(newer.id, True)
    assert history_state.selected_ids == [newer.id]
    assert [entry.is_selected for entry in history_state.entries] == [True, False]
    assert history_state.has_selection
    assert not history_state.is_all_selected
    history_state.select(older.id, True)
    assert history_state.selected_ids == [older.id, newer.id]
    assert history_state.is_all_selected
    history_state.select(newer.id, False)
    history_state.select(newer.id, False)
    assert history_state.selected_ids == [older.id]
    assert [entry.is_selected for entry in history_state.entries] == [False, True]
    history_state.select(older.id, False)
    assert not history_state.has_selection


def test_select_status_selects_the_downloads_of_the_page_only(history_state, user):
    created = _create_downloads(user, state.HISTORY_PAGE_SIZE + 2)
    with db.connect() as connection:
        connection.execute("UPDATE downloads SET status = ?", (downloads.STATUS_FAILED,))
    history_state.load()
    history_state.select_status(downloads.STATUS_FAILED)
    assert history_state.selected_ids == sorted(
        download.id for download in created[: state.HISTORY_PAGE_SIZE]
    )
    assert history_state.is_all_selected
    assert history_state.has_failed
    assert not history_state.has_completed
    history_state.next_page()
    assert history_state.selected_ids == []
    history_state.select_status(downloads.STATUS_FAILED)
    assert history_state.selected_ids == sorted(
        download.id for download in created[state.HISTORY_PAGE_SIZE :]
    )


def test_select_status_selects_the_downloads_with_the_status_and_only_them(history_state, user):
    queued, failed_2, completed_2, failed_1, completed_1 = _create_downloads(user, 5)
    with db.connect() as connection:
        for status, selected in (
            (downloads.STATUS_COMPLETED, (completed_1, completed_2)),
            (downloads.STATUS_FAILED, (failed_1, failed_2)),
        ):
            connection.execute(
                "UPDATE downloads SET status = ? WHERE id IN (?, ?)",
                (status, *(download.id for download in selected)),
            )
    history_state.load()
    assert history_state.has_completed
    assert history_state.has_failed
    history_state.select(queued.id, True)
    history_state.select(completed_1.id, True)
    history_state.select_status(downloads.STATUS_FAILED)
    # the selection is replaced
    assert history_state.selected_ids == [failed_1.id, failed_2.id]
    assert [entry.id for entry in history_state.entries if entry.is_selected] == [
        failed_2.id,
        failed_1.id,
    ]
    assert not history_state.has_selected_files
    history_state.select_status(downloads.STATUS_COMPLETED)
    assert history_state.selected_ids == [completed_1.id, completed_2.id]
    assert history_state.has_selected_files
    assert not history_state.is_all_selected
    # no download of the page has the status
    history_state.select_status(downloads.STATUS_EXPIRED)
    assert history_state.selected_ids == []
    assert not history_state.has_selection


def test_select_status_without_downloads(history_state, user):
    history_state.load()
    assert not history_state.has_completed
    assert not history_state.has_failed
    history_state.select_status(downloads.STATUS_COMPLETED)
    assert history_state.selected_ids == []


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
    assert history_state.entries == _entries(created[: state.HISTORY_PAGE_SIZE])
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
    assert history_state.entries == _entries([own])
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
    assert history_state.entries == _entries(created[state.HISTORY_PAGE_SIZE :])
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
    assert history_state.entries == _entries(created)
    assert history_state.offset == 0


def test_previous_page_shows_the_more_recent_downloads(history_state, user):
    created = _create_downloads(user, state.HISTORY_PAGE_SIZE + 1)
    history_state.load()
    history_state.next_page()
    history_state.previous_page()
    assert history_state.entries == _entries(created[: state.HISTORY_PAGE_SIZE])
    assert history_state.offset == 0


def test_previous_page_stays_on_the_first_page(history_state, user):
    created = _create_downloads(user, 2)
    history_state.load()
    history_state.previous_page()
    assert history_state.entries == _entries(created)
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
    assert history_state.entries == _entries(created[state.HISTORY_PAGE_SIZE :])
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
