"""Downloads of yudo: their records, their execution in background, and their deletion.

:copyright: Copyright (C) 2026 Alberto Pettarin
:license: GNU General Public License v3.0 (see the LICENSE file for details)
"""

import asyncio
import logging
import os
import shutil
import threading
import time
from collections.abc import Callable, Collection
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from yudo import auth, db, ytdlp

CLEANUP_INTERVAL_SECONDS = 60
DOWNLOADS_DIR_DEFAULT = "downloads"
DOWNLOADS_DIR_ENV_VAR = "YUDO_DOWNLOADS_DIR"
# the columns of a download, in the order of the fields of ``Download``
DOWNLOAD_COLUMNS = (
    "codec",
    "completed_at",
    "created_at",
    "error",
    "eta_seconds",
    "expires_at",
    "file_name",
    "file_size",
    "format",
    "format_id",
    "id",
    "kind",
    "progress_percent",
    "quality",
    "retain",
    "speed_bytes_per_second",
    "started_at",
    "status",
    "title",
    "url",
)
INTERRUPTED_ERROR = "The download was interrupted by a restart of the application."
MAX_CONCURRENT_DOWNLOADS = 2
# the largest integer that SQLite stores
MAX_INTEGER = 2**63 - 1
# the progress of a running download is recorded, and its deletion noticed, this often
PROGRESS_INTERVAL_SECONDS = 1
RETENTION_SECONDS = 60 * 60
SELECT_DOWNLOADS = (
    f"SELECT {', '.join(f'downloads.{column}' for column in DOWNLOAD_COLUMNS)}, users.username "
    "FROM downloads JOIN users ON users.id = downloads.user_id "
)
STATUS_COMPLETED = "completed"
STATUS_DOWNLOADING = "downloading"
STATUS_EXPIRED = "expired"
STATUS_FAILED = "failed"
STATUS_QUEUED = "queued"
UNEXPECTED_ERROR = "The download failed for an unexpected error."
# a download in these statuses has no file to retain, and will not have one
UNRETAINABLE_STATUSES = frozenset({STATUS_EXPIRED, STATUS_FAILED})
VALID_STATUSES = frozenset(
    {STATUS_COMPLETED, STATUS_DOWNLOADING, STATUS_EXPIRED, STATUS_FAILED, STATUS_QUEUED}
)

logger = logging.getLogger(__name__)

# the downloads beyond the maximum wait, queued, for one of these slots
_slots = threading.BoundedSemaphore(MAX_CONCURRENT_DOWNLOADS)


class CancelledError(Exception):
    """Raised to stop a running download that its user deleted."""


@dataclass(frozen=True)
class Download:
    """A download requested by a user.

    A download is either the one of a format listed by the analysis of the URL,
    identified by ``format_id``, or a quick one, without analysis, of the format closest
    to the ``codec``, ``format``, and ``quality`` options: the fields of the other are empty.

    Attributes:
        codec: The preferred codec of the video, for a quick download.
        completed_at: When the download completed or failed, in seconds since the epoch.
        created_at: When the download was requested, in seconds since the epoch.
        error: Why the download failed, or an empty string.
        eta_seconds: The estimated number of seconds left, while the download runs, if known.
        expires_at: When the file is deleted, in seconds since the epoch,
            or None if it is retained or the download did not complete.
        file_name: The name of the downloaded file. Until the download completes,
            the name chosen by the user, or an empty string.
        file_size: The size of the downloaded file, in bytes, once the download completed.
        format: The format of the file, for a quick download.
        format_id: The identifier of the format, for a download after an analysis.
        id: The identifier of the download.
        kind: The kind of the format: ``audio`` (audio only) or ``video``.
        progress_percent: The part of the file that was downloaded, from 0 to 100, if known:
            a video and its audio are two files, downloaded one after the other.
        quality: The quality, for a quick download.
        retain: Whether the file is retained, instead of being deleted after 1 hour.
        speed_bytes_per_second: The speed of the download, in bytes per second,
            while the download runs, if known.
        started_at: When the download started to run, in seconds since the epoch.
        status: ``queued``, ``downloading``, ``completed``, ``failed``,
            or ``expired`` if the file was deleted.
        title: The title of the video, if known.
        url: The URL of the video.
        username: The user who requested the download.
    """

    codec: str
    completed_at: int | None
    created_at: int
    error: str
    eta_seconds: int | None
    expires_at: int | None
    file_name: str
    file_size: int | None
    format: str
    format_id: str
    id: int
    kind: str
    progress_percent: int | None
    quality: str
    retain: bool
    speed_bytes_per_second: int | None
    started_at: int | None
    status: str
    title: str
    url: str
    username: str


class NotRetainableError(Exception):
    """Raised when the retention of a download that has no file anymore is changed.

    Attributes:
        status: The status of the download: ``failed`` or ``expired``.
    """

    def __init__(self, status: str) -> None:
        """Create the error.

        Args:
            status: The status of the download.
        """
        super().__init__(f"The retention of a download cannot be changed when it is {status}.")
        self.status = status


def _from_row(row: tuple[Any, ...]) -> Download:
    """Build a download from a row of the DB.

    Args:
        row: A row selected by ``SELECT_DOWNLOADS``.

    Returns:
        The download.
    """
    values = dict(zip((*DOWNLOAD_COLUMNS, "username"), row, strict=True))
    values["retain"] = bool(values["retain"])
    return Download(**values)


def _insert(username: str, values: dict[str, Any]) -> Download:
    """Record a download requested by a user, queued.

    Args:
        username: The user.
        values: The values of the columns of the download, already checked.

    Returns:
        The download.

    Raises:
        UnknownUserError: If the user does not exist.
    """
    values = values | {"created_at": int(time.time()), "error": "", "status": STATUS_QUEUED}
    with db.connect() as connection:
        user = connection.execute("SELECT id FROM users WHERE username = ?", (username,)).fetchone()
        if user is None:
            msg = f"Unknown user: {username!r}"
            raise auth.UnknownUserError(msg)
        values["user_id"] = user[0]
        row = connection.execute(
            f"INSERT INTO downloads ({', '.join(values)}) "
            f"VALUES ({', '.join('?' * len(values))}) RETURNING id",
            list(values.values()),
        ).fetchone()
        return _from_row(
            connection.execute(SELECT_DOWNLOADS + "WHERE downloads.id = ?", (row[0],)).fetchone()
        )


def _progress_recorder(download_id: int) -> Callable[[ytdlp.Progress], None]:
    """Create what records the progress of a running download, and notices its deletion.

    Args:
        download_id: The identifier of the download.

    Returns:
        A function that takes the progress of the download, and records it,
        but not more often than every ``PROGRESS_INTERVAL_SECONDS``, unless a file is complete.
        It raises ``CancelledError`` if the download is not running anymore,
        because its user deleted it: so the download stops.
    """
    recorded_at = 0.0

    def record(progress: ytdlp.Progress) -> None:
        nonlocal recorded_at
        now = time.monotonic()
        if progress.percent != 100 and now - recorded_at < PROGRESS_INTERVAL_SECONDS:
            return
        recorded_at = now
        with db.connect() as connection:
            updated = connection.execute(
                "UPDATE downloads SET eta_seconds = ?, progress_percent = ?, "
                "speed_bytes_per_second = ? WHERE id = ? AND status = ?",
                (
                    progress.eta_seconds,
                    progress.percent,
                    progress.speed_bytes_per_second,
                    download_id,
                    STATUS_DOWNLOADING,
                ),
            ).rowcount
        if not updated:
            raise CancelledError

    return record


def _remove_files(download_id: int) -> None:
    """Delete the files of a download, if any.

    Args:
        download_id: The identifier of the download.
    """
    shutil.rmtree(get_download_dir(download_id), ignore_errors=True)


def _run_in_slot(download_id: int) -> None:
    """Run a download, as soon as fewer than the maximum are running.

    Args:
        download_id: The identifier of the download.
    """
    with _slots:
        run(download_id)


def _where(username: str, statuses: Collection[str] | None) -> tuple[str, list[Any]]:
    """Build the condition that selects the downloads of a user.

    Args:
        username: The user.
        statuses: The statuses of the downloads to select, or None (or empty) for all.

    Returns:
        The ``WHERE`` clause, to append to ``SELECT_DOWNLOADS``, and its parameters.

    Raises:
        ValueError: If a status is not valid.
    """
    selected = sorted(set(statuses or ()))
    for status in selected:
        if status not in VALID_STATUSES:
            msg = f"Unknown status: {status!r} (valid: {', '.join(sorted(VALID_STATUSES))})"
            raise ValueError(msg)
    condition = "WHERE users.username = ? "
    if selected:
        condition += f"AND downloads.status IN ({', '.join('?' * len(selected))}) "
    return condition, [username, *selected]


def count_for_user(username: str, *, statuses: Collection[str] | None = None) -> int:
    """Count the downloads of a user.

    Args:
        username: The user.
        statuses: The statuses of the downloads to count, or None (or empty) for all.

    Returns:
        The number of downloads.

    Raises:
        ValueError: If a status is not valid.
    """
    condition, parameters = _where(username, statuses)
    with db.connect() as connection:
        row = connection.execute(
            "SELECT COUNT(*) FROM downloads JOIN users ON users.id = downloads.user_id "
            + condition,
            parameters,
        ).fetchone()
    return int(row[0])


def create(
    username: str,
    url: str,
    kind: str,
    format_id: str,
    *,
    file_name: str = "",
    retain: bool = False,
    title: str = "",
) -> Download:
    """Record the download of a format listed by the analysis of a URL, without starting it.

    Args:
        username: The user.
        url: The URL of the video.
        kind: The kind of the format: ``audio`` (audio only) or ``video``.
        format_id: The identifier of the format.
        file_name: The name of the file, without the extension,
            or an empty string to name it after the title of the video.
        retain: Whether to retain the file, instead of deleting it after 1 hour.
        title: The title of the video, if known.

    Returns:
        The download, queued.

    Raises:
        UnknownUserError: If the user does not exist.
        ValueError: If the URL, the kind, the identifier of the format,
            or the name of the file is not valid.
    """
    return _insert(
        username,
        {
            "codec": "",
            "file_name": ytdlp.validate_file_name(file_name),
            "format": "",
            "format_id": ytdlp.validate_format_id(format_id),
            "kind": ytdlp.validate_kind(kind),
            "quality": "",
            "retain": int(retain),
            "title": title,
            "url": ytdlp.validate_url(url),
        },
    )


def create_quick(
    username: str,
    url: str,
    kind: str,
    *,
    codec: str = ytdlp.DEFAULT_CODEC,
    file_name: str = "",
    format: str = ytdlp.DEFAULT_FORMAT,
    quality: str = ytdlp.DEFAULT_QUALITY,
    retain: bool = False,
) -> Download:
    """Record a quick download, of a URL that was not analyzed, without starting it.

    Args:
        username: The user.
        url: The URL of the video.
        kind: What to download: ``audio`` (audio only) or ``video``.
        codec: The preferred codec of the video; ``auto`` for an audio.
        file_name: The name of the file, without the extension,
            or an empty string to name it after the title of the video.
        format: The format of the file.
        quality: The quality.
        retain: Whether to retain the file, instead of deleting it after 1 hour.

    Returns:
        The download, queued: its title is unknown until it completes.

    Raises:
        UnknownUserError: If the user does not exist.
        ValueError: If the URL, an option, or the name of the file is not valid.
    """
    kind, codec, format, quality = ytdlp.validate_quick_options(kind, codec, format, quality)
    return _insert(
        username,
        {
            "codec": codec,
            "file_name": ytdlp.validate_file_name(file_name),
            "format": format,
            "format_id": "",
            "kind": kind,
            "quality": quality,
            "retain": int(retain),
            "title": "",
            "url": ytdlp.validate_url(url),
        },
    )


def delete(username: str, download_id: int) -> bool:
    """Delete a download of a user, and its files.

    A download that is queued does not start, and one that is running stops
    as soon as it reports its progress.

    Args:
        username: The user.
        download_id: The identifier of the download.

    Returns:
        Whether the download was deleted: not if it does not exist,
        or it is the one of another user.
    """
    with db.connect() as connection:
        deleted = connection.execute(
            "DELETE FROM downloads WHERE id = ? "
            "AND user_id = (SELECT id FROM users WHERE username = ?)",
            (download_id, username),
        ).rowcount
    if deleted:
        _remove_files(download_id)
    return bool(deleted)


def delete_expired(now: int | None = None) -> int:
    """Delete the files of the completed downloads whose time to live is over.

    The downloads are kept, marked as expired.

    Args:
        now: The current time, in seconds since the epoch, or None to read the clock.

    Returns:
        The number of downloads whose files were deleted.
    """
    with db.connect() as connection:
        rows = connection.execute(
            "UPDATE downloads SET status = ? WHERE status = ? AND expires_at <= ? RETURNING id",
            (STATUS_EXPIRED, STATUS_COMPLETED, int(time.time()) if now is None else now),
        ).fetchall()
    for row in rows:
        _remove_files(row[0])
    return len(rows)


def fail_interrupted() -> int:
    """Mark as failed the downloads that a previous run of the application did not finish.

    To be called when the application starts, before any download does.

    Returns:
        The number of downloads marked as failed.
    """
    with db.connect() as connection:
        rows = connection.execute(
            "UPDATE downloads SET status = ?, error = ?, completed_at = ?, "
            "eta_seconds = NULL, speed_bytes_per_second = NULL "
            "WHERE status IN (?, ?) RETURNING id",
            (STATUS_FAILED, INTERRUPTED_ERROR, int(time.time()), STATUS_DOWNLOADING, STATUS_QUEUED),
        ).fetchall()
    for row in rows:
        _remove_files(row[0])
    return len(rows)


def get(username: str, download_id: int) -> Download | None:
    """Get a download of a user.

    Args:
        username: The user.
        download_id: The identifier of the download.

    Returns:
        The download, or None if it does not exist or it is the one of another user.
    """
    with db.connect() as connection:
        row = connection.execute(
            SELECT_DOWNLOADS + "WHERE downloads.id = ? AND users.username = ?",
            (download_id, username),
        ).fetchone()
    return None if row is None else _from_row(row)


def get_download_dir(download_id: int) -> Path:
    """Get the directory of the files of a download.

    Args:
        download_id: The identifier of the download.

    Returns:
        A directory that no other download uses, which may not exist.
    """
    return get_downloads_dir() / str(download_id)


def get_downloads_dir() -> Path:
    """Get the directory of the downloaded files.

    Returns:
        The value of the YUDO_DOWNLOADS_DIR environment variable if set,
        otherwise ``downloads`` in the current working directory.
    """
    return Path(os.environ.get(DOWNLOADS_DIR_ENV_VAR) or DOWNLOADS_DIR_DEFAULT)


def get_file_path(download: Download) -> Path:
    """Get the path of the file of a completed download.

    Args:
        download: The download.

    Returns:
        The path of the file, in the directory of the download:
        the file does not exist if it was deleted.
    """
    return get_download_dir(download.id) / Path(download.file_name).name


def list_for_user(
    username: str,
    *,
    statuses: Collection[str] | None = None,
    limit: int | None = None,
    offset: int = 0,
) -> list[Download]:
    """List the downloads of a user.

    Args:
        username: The user.
        statuses: The statuses of the downloads to list, or None (or empty) for all.
        limit: The maximum number of downloads to list, or None for no maximum.
        offset: The number of downloads to skip, from the most recent.

    Returns:
        The downloads, the most recent first.

    Raises:
        ValueError: If a status, the limit, or the offset is not valid.
    """
    if limit is not None and not 1 <= limit <= MAX_INTEGER:
        msg = f"Invalid limit: {limit} (it must be at least 1)"
        raise ValueError(msg)
    if not 0 <= offset <= MAX_INTEGER:
        msg = f"Invalid offset: {offset} (it cannot be negative)"
        raise ValueError(msg)
    condition, parameters = _where(username, statuses)
    with db.connect() as connection:
        rows = connection.execute(
            SELECT_DOWNLOADS + condition + "ORDER BY downloads.id DESC LIMIT ? OFFSET ?",
            (*parameters, -1 if limit is None else limit, offset),
        ).fetchall()
    return [_from_row(row) for row in rows]


def run(download_id: int) -> None:
    """Run a queued download, and record its outcome.

    The download does nothing if it is not queued, e.g. because it already ran.

    Args:
        download_id: The identifier of the download.
    """
    with db.connect() as connection:
        row = connection.execute(
            "UPDATE downloads SET status = ?, started_at = ? WHERE id = ? AND status = ? "
            "RETURNING url, kind, format_id, file_name, codec, format, quality",
            (STATUS_DOWNLOADING, int(time.time()), download_id, STATUS_QUEUED),
        ).fetchone()
    if row is None:
        return
    url, kind, format_id, file_name, codec, format, quality = row
    directory = get_download_dir(download_id)
    on_progress = _progress_recorder(download_id)
    try:
        if format_id:
            downloaded = ytdlp.download(url, kind, format_id, directory, file_name, on_progress)
        else:
            downloaded = ytdlp.download_quick(
                url, kind, codec, format, quality, directory, file_name, on_progress
            )
        file_size = downloaded.path.stat().st_size
    except CancelledError:
        # the user deleted the download while it was running
        _remove_files(download_id)
        return
    except Exception as err:
        if isinstance(err, ytdlp.YtdlpError):
            error = str(err)
        else:
            logger.exception("Download %d failed", download_id)
            error = UNEXPECTED_ERROR
        _remove_files(download_id)
        with db.connect() as connection:
            connection.execute(
                "UPDATE downloads SET status = ?, error = ?, completed_at = ?, "
                "eta_seconds = NULL, speed_bytes_per_second = NULL WHERE id = ?",
                (STATUS_FAILED, error, int(time.time()), download_id),
            )
        return
    now = int(time.time())
    with db.connect() as connection:
        updated = connection.execute(
            "UPDATE downloads SET status = ?, file_name = ?, file_size = ?, completed_at = ?, "
            # whether to retain the file is read now: the user can change it while the download runs
            "expires_at = CASE WHEN retain THEN NULL ELSE ? END, "
            "eta_seconds = NULL, progress_percent = 100, "
            "speed_bytes_per_second = NULL, "
            "title = CASE WHEN ? != '' THEN ? ELSE title END WHERE id = ?",
            (
                STATUS_COMPLETED,
                downloaded.path.name,
                file_size,
                now,
                now + RETENTION_SECONDS,
                downloaded.title,
                downloaded.title,
                download_id,
            ),
        ).rowcount
    if not updated:
        # the user was deleted meanwhile, and the download with it
        _remove_files(download_id)


async def run_housekeeping() -> None:
    """Keep the downloads tidy, for as long as the application runs.

    Mark as failed the downloads interrupted by the previous stop of the application,
    then delete the expired files, every minute.
    """
    await asyncio.to_thread(fail_interrupted)
    while True:
        try:
            await asyncio.to_thread(delete_expired)
        except Exception:
            logger.exception("Cannot delete the expired downloads")
        await asyncio.sleep(CLEANUP_INTERVAL_SECONDS)


def set_retain(username: str, download_id: int, retain: bool) -> Download | None:
    """Change whether the file of a download of a user is retained.

    The file of a completed download that is not retained anymore is deleted
    1 hour after this change, not after the download completed.
    Nothing changes if the download is retained, or not, already.

    Args:
        username: The user.
        download_id: The identifier of the download.
        retain: Whether the file is retained, instead of being deleted after 1 hour.

    Returns:
        The download after the change, or None if it does not exist,
        or it is the one of another user.

    Raises:
        NotRetainableError: If the download failed, or its file was deleted already.
    """
    with db.connect() as connection:
        connection.execute(
            # the values on the right are the ones before the change
            "UPDATE downloads SET expires_at = CASE WHEN retain = ? THEN expires_at "
            "WHEN status = ? AND NOT ? THEN ? ELSE NULL END, retain = ? "
            "WHERE id = ? AND user_id = (SELECT id FROM users WHERE username = ?) "
            "AND status NOT IN (?, ?)",
            (
                retain,
                STATUS_COMPLETED,
                retain,
                int(time.time()) + RETENTION_SECONDS,
                retain,
                download_id,
                username,
                *sorted(UNRETAINABLE_STATUSES),
            ),
        )
    download = get(username, download_id)
    if download is not None and download.status in UNRETAINABLE_STATUSES:
        raise NotRetainableError(download.status)
    return download


def start(download_id: int) -> threading.Thread:
    """Start a queued download in background.

    At most ``MAX_CONCURRENT_DOWNLOADS`` downloads run at the same time:
    the others stay queued until one of them ends.

    Args:
        download_id: The identifier of the download.

    Returns:
        The thread that runs the download. It does not prevent the application
        from stopping: a download interrupted so is marked as failed at the next start.
    """
    thread = threading.Thread(
        target=_run_in_slot,
        args=(download_id,),
        daemon=True,
        name=f"yudo-download-{download_id}",
    )
    thread.start()
    return thread
