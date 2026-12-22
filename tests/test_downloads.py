"""Tests for the downloads: records, execution in background, and deletion.

:copyright: Copyright (C) 2026 Alberto Pettarin
:license: GNU General Public License v3.0 (see the LICENSE file for details)
"""

import asyncio
import time
from pathlib import Path

import pytest

from tests.conftest import TEST_URL
from yudo import auth, db, downloads, ytdlp

OTHER_USERNAME = "other"


@pytest.fixture
def other_user() -> str:
    """Create a second user, and return its username."""
    auth.create_user(OTHER_USERNAME, "secret")
    return OTHER_USERNAME


def _count_downloads() -> int:
    with db.connect() as connection:
        return int(connection.execute("SELECT COUNT(*) FROM downloads").fetchone()[0])


def _create(username: str, **kwargs) -> downloads.Download:
    return downloads.create(username, TEST_URL, ytdlp.KIND_VIDEO, "18", **kwargs)


def _fake_download(title: str = "Me at the zoo", ext: str = "mp4", progress=(), snapshots=None):
    """Create what replaces a download of yt-dlp: it reports the progress, then writes a file.

    After each progress, the download as the DB has it is appended to ``snapshots``, if given.
    """

    def download(url, kind, *options):
        *_, directory, file_name, on_progress = options
        directory.mkdir(parents=True)
        for reported in progress:
            on_progress(reported)
            if snapshots is not None:
                snapshots.append(_get(int(directory.name)))
        path = directory / f"{file_name or title}.{ext}"
        path.write_bytes(b"media")
        return ytdlp.Downloaded(path=path, title=title)

    return download


def _get(download_id: int) -> downloads.Download | None:
    """Get a download, whoever its user is."""
    with db.connect() as connection:
        row = connection.execute(
            downloads.SELECT_DOWNLOADS + "WHERE downloads.id = ?", (download_id,)
        ).fetchone()
    return None if row is None else downloads._from_row(row)


def _progress(percent: int | None, speed: int | None = 1000, eta: int | None = 10):
    return ytdlp.Progress(eta_seconds=eta, percent=percent, speed_bytes_per_second=speed)


def _set(download_id: int, **values) -> None:
    assignments = ", ".join(f"{column} = ?" for column in values)
    with db.connect() as connection:
        connection.execute(
            f"UPDATE downloads SET {assignments} WHERE id = ?", (*values.values(), download_id)
        )


def _write_file(download_id: int) -> Path:
    directory = downloads.get_download_dir(download_id)
    directory.mkdir(parents=True)
    path = directory / "file.mp4"
    path.write_bytes(b"media")
    return path


def test_count_for_user_counts_the_downloads_in_the_statuses(user, other_user):
    failed = _create(user)
    _create(user)
    _create(other_user)
    _set(failed.id, status=downloads.STATUS_FAILED)
    assert downloads.count_for_user(user) == 2
    assert downloads.count_for_user(user, statuses=[]) == 2
    assert downloads.count_for_user(user, statuses=[downloads.STATUS_FAILED]) == 1
    assert downloads.count_for_user(user, statuses=[downloads.STATUS_COMPLETED]) == 0
    assert downloads.count_for_user("nobody") == 0


def test_count_for_user_rejects_an_unknown_status(user):
    with pytest.raises(ValueError, match="Unknown status: 'done'"):
        downloads.count_for_user(user, statuses=[downloads.STATUS_FAILED, "done"])


def test_create_does_not_retain_the_file_by_default(user):
    download = _create(user)
    assert download.file_name == ""
    assert download.retain is False
    assert download.title == ""


def test_create_queues_the_download(user):
    before = int(time.time())
    download = downloads.create(
        user, f" {TEST_URL} ", ytdlp.KIND_AUDIO, "140", file_name=" song ", retain=True, title="T"
    )
    assert download == downloads.Download(
        codec="",
        completed_at=None,
        created_at=download.created_at,
        error="",
        eta_seconds=None,
        expires_at=None,
        file_name="song",
        file_size=None,
        format="",
        format_id="140",
        id=1,
        kind=ytdlp.KIND_AUDIO,
        progress_percent=None,
        quality="",
        retain=True,
        speed_bytes_per_second=None,
        started_at=None,
        status=downloads.STATUS_QUEUED,
        title="T",
        url=TEST_URL,
        username=user,
    )
    assert before <= download.created_at <= int(time.time())
    assert downloads.get(user, download.id) == download


def test_create_quick_asks_for_the_best_by_default(user):
    for kind in (ytdlp.KIND_AUDIO, ytdlp.KIND_VIDEO):
        download = downloads.create_quick(user, TEST_URL, kind)
        assert download.codec == "auto"
        assert download.file_name == ""
        assert download.format == "auto"
        assert download.format_id == ""
        assert download.kind == kind
        assert download.quality == "best"
        assert download.retain is False


def test_create_quick_queues_the_download(user):
    before = int(time.time())
    download = downloads.create_quick(
        user,
        f" {TEST_URL} ",
        ytdlp.KIND_VIDEO,
        codec="h264",
        file_name=" clip ",
        format="mp4",
        quality="720p",
        retain=True,
    )
    assert download == downloads.Download(
        codec="h264",
        completed_at=None,
        created_at=download.created_at,
        error="",
        eta_seconds=None,
        expires_at=None,
        file_name="clip",
        file_size=None,
        format="mp4",
        format_id="",
        id=1,
        kind=ytdlp.KIND_VIDEO,
        progress_percent=None,
        quality="720p",
        retain=True,
        speed_bytes_per_second=None,
        started_at=None,
        status=downloads.STATUS_QUEUED,
        title="",
        url=TEST_URL,
        username=user,
    )
    assert before <= download.created_at <= int(time.time())
    assert downloads.get(user, download.id) == download


def test_create_quick_rejects_an_unknown_user():
    with pytest.raises(auth.UnknownUserError):
        downloads.create_quick("nobody", TEST_URL, ytdlp.KIND_VIDEO)
    assert _count_downloads() == 0


@pytest.mark.parametrize(
    "arguments",
    [
        {"url": "file:///etc/passwd"},
        {"kind": "both"},
        {"codec": "mpeg2"},
        {"format": "mp3"},
        {"quality": "128k"},
        {"kind": ytdlp.KIND_AUDIO, "codec": "h264"},
        {"kind": ytdlp.KIND_AUDIO, "format": "mp4"},
        {"kind": ytdlp.KIND_AUDIO, "quality": "720p"},
        {"file_name": "a" * 151},
    ],
)
def test_create_quick_rejects_invalid_values(user, arguments):
    values = {"url": TEST_URL, "kind": ytdlp.KIND_VIDEO} | arguments
    with pytest.raises(ValueError, match="must"):
        downloads.create_quick(user, values.pop("url"), values.pop("kind"), **values)
    assert _count_downloads() == 0


def test_create_rejects_an_unknown_user():
    with pytest.raises(auth.UnknownUserError):
        _create("nobody")
    assert _count_downloads() == 0


@pytest.mark.parametrize(
    "arguments",
    [
        {"url": "file:///etc/passwd"},
        {"kind": "both"},
        {"format_id": "best/worst"},
        {"file_name": "a" * 151},
    ],
)
def test_create_rejects_invalid_values(user, arguments):
    values = {"url": TEST_URL, "kind": ytdlp.KIND_VIDEO, "format_id": "18", "file_name": ""}
    values.update(arguments)
    with pytest.raises(ValueError, match="must|not valid"):
        downloads.create(
            user, values["url"], values["kind"], values["format_id"], file_name=values["file_name"]
        )
    assert _count_downloads() == 0


def test_delete_deletes_the_download_and_its_files(user):
    download = _create(user)
    kept = _create(user)
    path = _write_file(download.id)
    kept_path = _write_file(kept.id)
    _set(download.id, status=downloads.STATUS_COMPLETED)
    assert downloads.delete(user, download.id) is True
    assert downloads.get(user, download.id) is None
    assert not path.parent.exists()
    assert downloads.list_for_user(user) == [kept]
    assert kept_path.is_file()
    # there is nothing left to delete
    assert downloads.delete(user, download.id) is False


def test_delete_does_not_delete_a_missing_download(user):
    assert downloads.delete(user, 42) is False
    assert downloads.delete("nobody", 42) is False


def test_delete_does_not_delete_the_download_of_another_user(user, other_user):
    download = _create(other_user)
    path = _write_file(download.id)
    assert downloads.delete(user, download.id) is False
    assert downloads.get(other_user, download.id) == download
    assert path.is_file()


def test_delete_prevents_a_queued_download_from_running(user, mocker):
    download_file = mocker.patch.object(ytdlp, "download")
    download = _create(user)
    assert downloads.delete(user, download.id) is True
    downloads.run(download.id)
    download_file.assert_not_called()
    assert _count_downloads() == 0


def test_delete_tolerates_missing_files(user):
    download = _create(user)
    assert downloads.delete(user, download.id) is True


def test_delete_expired_deletes_the_files_and_keeps_the_download(user):
    download = _create(user)
    path = _write_file(download.id)
    _set(download.id, status=downloads.STATUS_COMPLETED, expires_at=1000)
    assert downloads.delete_expired(now=1000) == 1
    assert not path.parent.exists()
    assert downloads.get(user, download.id).status == downloads.STATUS_EXPIRED
    assert downloads.delete_expired(now=1000) == 0


def test_delete_expired_keeps_the_files_that_are_not_expired_yet(user):
    download = _create(user)
    path = _write_file(download.id)
    _set(download.id, status=downloads.STATUS_COMPLETED, expires_at=1000)
    assert downloads.delete_expired(now=999) == 0
    assert path.is_file()
    assert downloads.get(user, download.id).status == downloads.STATUS_COMPLETED


def test_delete_expired_keeps_the_retained_files(user):
    download = _create(user, retain=True)
    path = _write_file(download.id)
    _set(download.id, status=downloads.STATUS_COMPLETED)
    assert downloads.delete_expired() == 0
    assert path.is_file()
    assert downloads.get(user, download.id).status == downloads.STATUS_COMPLETED


def test_delete_expired_reads_the_clock_by_default(user):
    expired = _create(user)
    fresh = _create(user)
    _set(expired.id, status=downloads.STATUS_COMPLETED, expires_at=int(time.time()) - 1)
    _set(fresh.id, status=downloads.STATUS_COMPLETED, expires_at=int(time.time()) + 60)
    assert downloads.delete_expired() == 1
    assert downloads.get(user, expired.id).status == downloads.STATUS_EXPIRED
    assert downloads.get(user, fresh.id).status == downloads.STATUS_COMPLETED


def test_delete_expired_tolerates_missing_files(user):
    download = _create(user)
    _set(download.id, status=downloads.STATUS_COMPLETED, expires_at=1000)
    assert downloads.delete_expired(now=2000) == 1


def test_fail_interrupted_fails_the_downloads_that_did_not_end(user):
    queued = _create(user)
    downloading = _create(user)
    completed = _create(user)
    partial = _write_file(downloading.id)
    kept = _write_file(completed.id)
    _set(
        downloading.id,
        status=downloads.STATUS_DOWNLOADING,
        eta_seconds=10,
        progress_percent=42,
        speed_bytes_per_second=1000,
    )
    _set(completed.id, status=downloads.STATUS_COMPLETED)
    assert downloads.fail_interrupted() == 2
    for download in (queued, downloading):
        failed = downloads.get(user, download.id)
        assert failed.status == downloads.STATUS_FAILED
        assert failed.error == downloads.INTERRUPTED_ERROR
        assert failed.completed_at is not None
        # nothing is being downloaded anymore
        assert failed.eta_seconds is None
        assert failed.speed_bytes_per_second is None
    assert downloads.get(user, downloading.id).progress_percent == 42
    assert not partial.parent.exists()
    assert kept.is_file()
    assert downloads.get(user, completed.id).status == downloads.STATUS_COMPLETED
    assert downloads.fail_interrupted() == 0


def test_get_does_not_return_a_missing_download(user):
    assert downloads.get(user, 42) is None


def test_get_does_not_return_the_download_of_another_user(user, other_user):
    download = _create(user)
    assert downloads.get(other_user, download.id) is None


def test_get_download_dir_is_unique_to_the_download(downloads_dir):
    assert downloads.get_download_dir(7) == downloads_dir / "7"


def test_get_downloads_dir_defaults_to_the_current_directory(monkeypatch):
    monkeypatch.delenv(downloads.DOWNLOADS_DIR_ENV_VAR)
    assert downloads.get_downloads_dir() == Path(downloads.DOWNLOADS_DIR_DEFAULT)


def test_get_downloads_dir_ignores_an_empty_environment_variable(monkeypatch):
    monkeypatch.setenv(downloads.DOWNLOADS_DIR_ENV_VAR, "")
    assert downloads.get_downloads_dir() == Path(downloads.DOWNLOADS_DIR_DEFAULT)


def test_get_downloads_dir_reads_the_environment_variable(downloads_dir):
    assert downloads.get_downloads_dir() == downloads_dir


@pytest.mark.parametrize("file_name", ["zoo.mp4", "../zoo.mp4", "/etc/zoo.mp4"])
def test_get_file_path_is_in_the_directory_of_the_download(user, file_name):
    download = _create(user)
    _set(download.id, status=downloads.STATUS_COMPLETED, file_name=file_name)
    path = downloads.get_file_path(downloads.get(user, download.id))
    assert path == downloads.get_download_dir(download.id) / "zoo.mp4"


def test_list_for_user_lists_a_page_of_the_downloads(user):
    first, second, third = (_create(user) for _ in range(3))
    assert downloads.list_for_user(user, limit=2) == [third, second]
    assert downloads.list_for_user(user, limit=2, offset=2) == [first]
    assert downloads.list_for_user(user, limit=2, offset=4) == []
    assert downloads.list_for_user(user, offset=1) == [second, first]
    assert downloads.list_for_user(user, limit=downloads.MAX_INTEGER) == [third, second, first]


def test_list_for_user_lists_the_downloads_in_the_statuses(user):
    failed, queued, completed = (_create(user) for _ in range(3))
    _set(failed.id, status=downloads.STATUS_FAILED)
    _set(completed.id, status=downloads.STATUS_COMPLETED)
    statuses = [downloads.STATUS_FAILED, downloads.STATUS_COMPLETED, downloads.STATUS_FAILED]
    assert [download.id for download in downloads.list_for_user(user, statuses=statuses)] == [
        completed.id,
        failed.id,
    ]
    assert downloads.list_for_user(user, statuses=[downloads.STATUS_QUEUED]) == [queued]
    assert downloads.list_for_user(user, statuses=[downloads.STATUS_EXPIRED]) == []
    assert len(downloads.list_for_user(user, statuses=[])) == 3
    assert len(downloads.list_for_user(user, statuses=statuses, limit=1, offset=1)) == 1


def test_list_for_user_lists_the_downloads_of_the_user_from_the_most_recent(user, other_user):
    first = _create(user)
    _create(other_user)
    last = _create(user)
    assert downloads.list_for_user(user) == [last, first]
    assert downloads.list_for_user("nobody") == []


@pytest.mark.parametrize(
    ("arguments", "message"),
    [
        ({"limit": 0}, "Invalid limit: 0"),
        ({"limit": -1}, "Invalid limit: -1"),
        ({"limit": 2**63}, "Invalid limit"),
        ({"offset": -1}, "Invalid offset: -1"),
        ({"offset": 2**63}, "Invalid offset"),
        ({"statuses": ["done"]}, "Unknown status: 'done'"),
        ({"statuses": "queued"}, "Unknown status"),
    ],
)
def test_list_for_user_rejects_invalid_values(user, arguments, message):
    _create(user)
    with pytest.raises(ValueError, match=message):
        downloads.list_for_user(user, **arguments)


def test_run_completes_the_download(user, mocker):
    download_file = mocker.patch.object(ytdlp, "download", side_effect=_fake_download())
    download = _create(user, file_name="zoo")
    before = int(time.time())
    downloads.run(download.id)
    directory = downloads.get_download_dir(download.id)
    download_file.assert_called_once_with(
        TEST_URL, ytdlp.KIND_VIDEO, "18", directory, "zoo", mocker.ANY
    )
    completed = downloads.get(user, download.id)
    assert completed.status == downloads.STATUS_COMPLETED
    assert completed.error == ""
    assert completed.file_name == "zoo.mp4"
    assert completed.file_size == len(b"media")
    assert completed.title == "Me at the zoo"
    assert before <= completed.started_at <= completed.completed_at <= int(time.time())
    assert download.started_at is None
    assert completed.expires_at == completed.completed_at + downloads.RETENTION_SECONDS
    assert (directory / "zoo.mp4").read_bytes() == b"media"


def test_run_completes_the_quick_download(user, mocker):
    download_file = mocker.patch.object(ytdlp, "download")
    download_quick = mocker.patch.object(
        ytdlp, "download_quick", side_effect=_fake_download(ext="mp3")
    )
    download = downloads.create_quick(
        user, TEST_URL, ytdlp.KIND_AUDIO, file_name="zoo", format="mp3", quality="128k"
    )
    downloads.run(download.id)
    directory = downloads.get_download_dir(download.id)
    download_file.assert_not_called()
    download_quick.assert_called_once_with(
        TEST_URL, ytdlp.KIND_AUDIO, "auto", "mp3", "128k", directory, "zoo", mocker.ANY
    )
    completed = downloads.get(user, download.id)
    assert completed.status == downloads.STATUS_COMPLETED
    assert completed.file_name == "zoo.mp3"
    # the title of a quick download is unknown until it completes
    assert download.title == ""
    assert completed.title == "Me at the zoo"
    assert (directory / "zoo.mp3").read_bytes() == b"media"


def test_run_deletes_the_files_of_a_download_deleted_meanwhile(user, mocker):
    download = _create(user)

    def delete_user_then_download(*args):
        with db.connect() as connection:
            connection.execute("DELETE FROM users")
        return _fake_download()(*args)

    mocker.patch.object(ytdlp, "download", side_effect=delete_user_then_download)
    downloads.run(download.id)
    assert _count_downloads() == 0
    assert not downloads.get_download_dir(download.id).exists()


def test_run_does_not_expire_a_retained_file(user, mocker):
    mocker.patch.object(ytdlp, "download", side_effect=_fake_download())
    download = _create(user, retain=True)
    downloads.run(download.id)
    completed = downloads.get(user, download.id)
    assert completed.status == downloads.STATUS_COMPLETED
    assert completed.expires_at is None
    assert downloads.delete_expired(now=completed.completed_at + 10**9) == 0


@pytest.mark.parametrize(
    "status",
    [
        downloads.STATUS_COMPLETED,
        downloads.STATUS_DOWNLOADING,
        downloads.STATUS_EXPIRED,
        downloads.STATUS_FAILED,
    ],
)
def test_run_does_nothing_if_the_download_is_not_queued(user, mocker, status):
    download_file = mocker.patch.object(ytdlp, "download")
    download = _create(user)
    _set(download.id, status=status)
    downloads.run(download.id)
    downloads.run(42)
    download_file.assert_not_called()
    assert downloads.get(user, download.id).status == status


async def test_run_housekeeping_deletes_the_expired_files_regularly(user, mocker):
    sleep = mocker.patch.object(asyncio, "sleep", side_effect=[None, None, asyncio.CancelledError])
    delete_expired = mocker.patch.object(downloads, "delete_expired", return_value=0)
    with pytest.raises(asyncio.CancelledError):
        await downloads.run_housekeeping()
    assert delete_expired.call_count == 3
    sleep.assert_called_with(downloads.CLEANUP_INTERVAL_SECONDS)


async def test_run_housekeeping_fails_the_interrupted_downloads_once(user, mocker):
    download = _create(user)
    mocker.patch.object(asyncio, "sleep", side_effect=[None, asyncio.CancelledError])
    fail_interrupted = mocker.spy(downloads, "fail_interrupted")
    with pytest.raises(asyncio.CancelledError):
        await downloads.run_housekeeping()
    fail_interrupted.assert_called_once_with()
    assert downloads.get(user, download.id).status == downloads.STATUS_FAILED


async def test_run_housekeeping_survives_an_error(mocker, caplog):
    mocker.patch.object(asyncio, "sleep", side_effect=[None, asyncio.CancelledError])
    delete_expired = mocker.patch.object(
        downloads, "delete_expired", side_effect=[RuntimeError("disk on fire"), 0]
    )
    with pytest.raises(asyncio.CancelledError):
        await downloads.run_housekeeping()
    assert delete_expired.call_count == 2
    assert "disk on fire" in caplog.text


def test_run_keeps_the_known_title_if_yt_dlp_finds_none(user, mocker):
    mocker.patch.object(ytdlp, "download", side_effect=_fake_download(title=""))
    download = _create(user, file_name="zoo", title="Known title")
    downloads.run(download.id)
    assert downloads.get(user, download.id).title == "Known title"


def test_run_marks_the_download_while_it_runs(user, mocker):
    download = _create(user)
    statuses = []

    def record_status(*args):
        statuses.append(downloads.get(user, download.id).status)
        return _fake_download()(*args)

    mocker.patch.object(ytdlp, "download", side_effect=record_status)
    downloads.run(download.id)
    assert statuses == [downloads.STATUS_DOWNLOADING]


def test_run_records_an_unexpected_error_without_its_details(user, mocker, caplog):
    mocker.patch.object(ytdlp, "download", side_effect=RuntimeError("secret detail"))
    download = _create(user)
    downloads.run(download.id)
    failed = downloads.get(user, download.id)
    assert failed.status == downloads.STATUS_FAILED
    assert failed.error == downloads.UNEXPECTED_ERROR
    assert "secret detail" in caplog.text


def test_run_records_the_error_of_yt_dlp(user, mocker):
    def fail(url, kind, format_id, directory, file_name, on_progress):
        directory.mkdir(parents=True)
        (directory / "video.mp4.part").write_bytes(b"partial")
        on_progress(_progress(42))
        raise ytdlp.YtdlpError("Requested format is not available")

    mocker.patch.object(ytdlp, "download", side_effect=fail)
    download = _create(user)
    downloads.run(download.id)
    failed = downloads.get(user, download.id)
    assert failed.status == downloads.STATUS_FAILED
    assert failed.error == "Requested format is not available"
    assert failed.completed_at is not None
    assert failed.expires_at is None
    assert failed.file_size is None
    # where the download stopped, but not how fast it was going
    assert failed.progress_percent == 42
    assert failed.eta_seconds is None
    assert failed.speed_bytes_per_second is None
    assert not downloads.get_download_dir(download.id).exists()


def test_run_records_the_progress_of_the_download(user, mocker):
    snapshots = []
    mocker.patch.object(time, "monotonic", side_effect=[100.0, 100.5, 101.0, 101.2])
    mocker.patch.object(
        ytdlp,
        "download",
        side_effect=_fake_download(
            progress=[
                _progress(10, speed=1000, eta=90),
                # too soon after the previous one: not recorded
                _progress(20, speed=2000, eta=80),
                _progress(None, speed=None, eta=None),
                # a complete file is always recorded
                _progress(100, speed=None, eta=None),
            ],
            snapshots=snapshots,
        ),
    )
    download = _create(user)
    downloads.run(download.id)
    assert [snapshot.status for snapshot in snapshots] == [downloads.STATUS_DOWNLOADING] * 4
    assert [
        (snapshot.progress_percent, snapshot.speed_bytes_per_second, snapshot.eta_seconds)
        for snapshot in snapshots
    ] == [(10, 1000, 90), (10, 1000, 90), (None, None, None), (100, None, None)]
    completed = downloads.get(user, download.id)
    assert completed.status == downloads.STATUS_COMPLETED
    assert completed.progress_percent == 100
    assert completed.eta_seconds is None
    assert completed.speed_bytes_per_second is None


@pytest.mark.parametrize("retain", [False, True])
def test_run_retains_the_file_as_the_user_asks_while_the_download_runs(user, mocker, retain):
    def change_then_download(*args):
        *_, directory, _file_name, _on_progress = args
        assert downloads.set_retain(user, int(directory.name), retain).retain is retain
        return _fake_download()(*args)

    mocker.patch.object(ytdlp, "download", side_effect=change_then_download)
    download = _create(user, retain=not retain)
    downloads.run(download.id)
    completed = downloads.get(user, download.id)
    assert completed.status == downloads.STATUS_COMPLETED
    assert completed.retain is retain
    assert completed.expires_at == (
        None if retain else completed.completed_at + downloads.RETENTION_SECONDS
    )


def test_run_stops_a_download_deleted_while_it_runs(user, mocker, caplog):
    def delete_then_report(url, kind, format_id, directory, file_name, on_progress):
        directory.mkdir(parents=True)
        (directory / "video.mp4.part").write_bytes(b"partial")
        on_progress(_progress(10))
        assert downloads.delete(user, int(directory.name)) is True
        # yt-dlp goes on, until it reports the progress again
        directory.mkdir(parents=True)
        (directory / "video.mp4.part").write_bytes(b"partial")
        on_progress(_progress(100))
        raise AssertionError("the download was not stopped")

    mocker.patch.object(ytdlp, "download", side_effect=delete_then_report)
    download = _create(user)
    downloads.run(download.id)
    assert _count_downloads() == 0
    assert not downloads.get_download_dir(download.id).exists()
    # a deletion is not an error
    assert caplog.records == []


@pytest.mark.parametrize("status", [downloads.STATUS_QUEUED, downloads.STATUS_DOWNLOADING])
def test_set_retain_changes_a_download_that_did_not_complete_yet(user, status):
    download = _create(user)
    _set(download.id, status=status)
    for retain in (True, False):
        changed = downloads.set_retain(user, download.id, retain)
        assert changed == downloads.get(user, download.id)
        assert changed.retain is retain
        assert changed.status == status
        # the file expires after the download completes
        assert changed.expires_at is None


def test_set_retain_changes_nothing_if_the_download_is_retained_or_not_already(user):
    expiring = _create(user)
    retained = _create(user, retain=True)
    _set(expiring.id, status=downloads.STATUS_COMPLETED, expires_at=12345)
    _set(retained.id, status=downloads.STATUS_COMPLETED)
    # asking again does not give the file another hour
    assert downloads.set_retain(user, expiring.id, False).expires_at == 12345
    assert downloads.get(user, expiring.id).retain is False
    again = downloads.set_retain(user, retained.id, True)
    assert again.retain is True
    assert again.expires_at is None


def test_set_retain_does_not_change_a_missing_download(user):
    assert downloads.set_retain(user, 42, True) is None
    assert downloads.set_retain("nobody", 42, True) is None


def test_set_retain_does_not_change_the_download_of_another_user(user, other_user):
    download = _create(other_user)
    _set(download.id, status=downloads.STATUS_COMPLETED, expires_at=12345)
    assert downloads.set_retain(user, download.id, True) is None
    unchanged = downloads.get(other_user, download.id)
    assert unchanged.retain is False
    assert unchanged.expires_at == 12345


def test_set_retain_expires_the_file_1_hour_after_the_change(user):
    download = _create(user, retain=True)
    path = _write_file(download.id)
    # the download completed long ago
    _set(download.id, status=downloads.STATUS_COMPLETED, completed_at=1000)
    before = int(time.time())
    changed = downloads.set_retain(user, download.id, False)
    assert changed.retain is False
    assert (
        before + downloads.RETENTION_SECONDS
        <= changed.expires_at
        <= int(time.time()) + downloads.RETENTION_SECONDS
    )
    assert downloads.delete_expired() == 0
    assert path.is_file()
    assert downloads.delete_expired(now=changed.expires_at + 1) == 1
    assert not path.exists()


@pytest.mark.parametrize("status", [downloads.STATUS_EXPIRED, downloads.STATUS_FAILED])
def test_set_retain_rejects_a_download_that_has_no_file_anymore(user, status):
    download = _create(user)
    _set(download.id, status=status, expires_at=12345)
    with pytest.raises(downloads.NotRetainableError, match=status) as error:
        downloads.set_retain(user, download.id, True)
    assert error.value.status == status
    unchanged = downloads.get(user, download.id)
    assert unchanged.retain is False
    assert unchanged.expires_at == 12345


def test_set_retain_retains_the_file_of_a_completed_download(user):
    download = _create(user)
    path = _write_file(download.id)
    _set(download.id, status=downloads.STATUS_COMPLETED, expires_at=12345)
    changed = downloads.set_retain(user, download.id, True)
    assert changed.retain is True
    assert changed.expires_at is None
    assert changed.status == downloads.STATUS_COMPLETED
    assert downloads.delete_expired(now=10**12) == 0
    assert path.is_file()


def test_start_queues_the_downloads_beyond_the_maximum(user, mocker):
    mocker.patch.object(ytdlp, "download", side_effect=_fake_download())
    download = _create(user)
    for _ in range(downloads.MAX_CONCURRENT_DOWNLOADS):
        downloads._slots.acquire()
    try:
        thread = downloads.start(download.id)
        thread.join(timeout=0.2)
        assert thread.is_alive()
        assert downloads.get(user, download.id).status == downloads.STATUS_QUEUED
    finally:
        for _ in range(downloads.MAX_CONCURRENT_DOWNLOADS):
            downloads._slots.release()
    thread.join(timeout=10)
    assert not thread.is_alive()
    assert downloads.get(user, download.id).status == downloads.STATUS_COMPLETED


def test_start_runs_the_download_in_background(user, mocker):
    mocker.patch.object(ytdlp, "download", side_effect=_fake_download())
    download = _create(user)
    thread = downloads.start(download.id)
    assert thread.daemon
    assert thread.name == f"yudo-download-{download.id}"
    thread.join(timeout=10)
    assert not thread.is_alive()
    assert downloads.get(user, download.id).status == downloads.STATUS_COMPLETED
