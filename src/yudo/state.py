"""State of the yudo Web application.

:copyright: Copyright (C) 2026 Alberto Pettarin
:license: GNU General Public License v3.0 (see the LICENSE file for details)
"""

import asyncio
import contextlib
import json
import os
import secrets
from collections.abc import AsyncIterator
from dataclasses import dataclass, replace

import reflex as rx

from yudo import api, auth, downloads, ytdlp

AUDIO_FORMAT_LABELS = {"auto": "Auto", "m4a": "M4A", "mp3": "MP3", "ogg": "OGG"}
AUDIO_QUALITY_LABELS = {
    "best": "Best",
    "192k": "192 kbps",
    "128k": "128 kbps",
    "96k": "96 kbps",
}
COOKIE_SECURE_ENV_VAR = "YUDO_COOKIE_SECURE"
DOWNLOAD_STARTED = (
    "Download of {video} started in background. Check the History page for its progress."
)
FORMAT_ERROR = "Select one of the formats."
FORMAT_FIELD = "format"
HISTORY_PAGE_SIZE = 20
HISTORY_REFRESH_SECONDS = 2
HISTORY_ROUTE = "/history"
# the history shows this many characters of the title of a video, at most
HISTORY_TITLE_LENGTH = 80
HOME_ROUTE = "/"
INFO_ROUTE = "/downloads"
KIND_LABELS = {"video": "Video", "audio": "Audio"}
LOGIN_ERROR = "Invalid username or password."
# the hidden frame that saves a file is removed after this long: the file is saved by then,
# or at least its download started, and goes on without the frame
SAVE_FRAME_SECONDS = 60
TRUE_VALUES = frozenset({"1", "on", "true", "yes"})
VIDEO_CODEC_LABELS = {"auto": "Auto", "h264": "H.264", "h265": "H.265", "vp9": "VP9", "av1": "AV1"}
VIDEO_FORMAT_LABELS = {"auto": "Auto", "mp4": "MP4", "webm": "WebM", "mkv": "MKV"}
VIDEO_QUALITY_LABELS = {
    "best": "Best",
    "2160p": "2160p",
    "1440p": "1440p",
    "1080p": "1080p",
    "720p": "720p",
    "480p": "480p",
    "360p": "360p",
    "240p": "240p",
}


@dataclass(frozen=True)
class HistoryEntry:
    """A download, as the history and the page of its details show it.

    Attributes:
        can_retain: Whether the user can change whether the file is retained:
            not if the download failed, or its file was deleted already.
        codec: The preferred codec of the video, for a quick download of a video.
        completed_at: When the download completed or failed, in seconds since the epoch.
        created_at: When the download was requested, in seconds since the epoch.
        error: Why the download failed, or an empty string.
        eta: The estimated time left, like ``1m 05s``, while the download runs, if known.
        expires_at: When the file is deleted, in seconds since the epoch,
            or None if it is retained or the download did not complete.
        file_name: The name of the downloaded file, or the one chosen by the user, if any.
        format: The format of the file, for a quick download; otherwise
            the identifier of the format chosen after the analysis, like ``ID 137``.
        id: The identifier of the download.
        is_selected: Whether the user selected the download, in the history.
        kind: What was downloaded: ``Video`` or ``Audio``.
        progress: The part of the file that was downloaded, from 0 to 100; 0 if unknown.
        progress_label: The part of the file that was downloaded, like ``42%``, if known.
        quality: The quality, for a quick download.
        retain: Whether the file is retained, instead of being deleted after 1 hour.
        short_title: The title, cut after ``HISTORY_TITLE_LENGTH`` characters,
            and followed by ``...`` if it is longer.
        size: The size of the downloaded file, like ``3.1 MB``, once the download completed.
        speed: The speed of the download, like ``1.6 MB/s``, while it runs, if known.
        started_at: When the download started to run, in seconds since the epoch.
        status: ``queued``, ``downloading``, ``completed``, ``failed``, or ``expired``.
        title: The title of the video, or its URL while the title is unknown.
        url: The URL of the video.
    """

    can_retain: bool
    codec: str
    completed_at: int | None
    created_at: int
    error: str
    eta: str
    expires_at: int | None
    file_name: str
    format: str
    id: int
    is_selected: bool
    kind: str
    progress: int
    progress_label: str
    quality: str
    retain: bool
    short_title: str
    size: str
    speed: str
    started_at: int | None
    status: str
    title: str
    url: str


def _cookie_secure() -> bool:
    """Check whether the session cookie must be sent over HTTPS only.

    Returns:
        Whether the YUDO_COOKIE_SECURE environment variable is set to a true value.
    """
    return os.environ.get(COOKIE_SECURE_ENV_VAR, "").strip().lower() in TRUE_VALUES


def _duration_label(seconds: int | None) -> str:
    """Describe a number of seconds.

    Args:
        seconds: The number of seconds, or None if unknown.

    Returns:
        The duration, like ``45s``, ``1m 05s``, or ``2h 03m``, or an empty string.
    """
    if seconds is None:
        return ""
    minutes, seconds = divmod(seconds, 60)
    hours, minutes = divmod(minutes, 60)
    if hours:
        return f"{hours}h {minutes:02d}m"
    return f"{minutes}m {seconds:02d}s" if minutes else f"{seconds}s"


def _history_entry(download: downloads.Download, *, is_selected: bool = False) -> HistoryEntry:
    """Describe a download, to show it.

    Args:
        download: The download.
        is_selected: Whether the user selected the download, in the history.

    Returns:
        The download, with the labels of its options and of its numbers.
    """
    is_audio = download.kind == ytdlp.KIND_AUDIO
    is_running = download.status == downloads.STATUS_DOWNLOADING
    if download.format_id:
        codec = quality = ""
        format_label = f"ID {download.format_id}"
    elif is_audio:
        codec = ""
        format_label = AUDIO_FORMAT_LABELS.get(download.format, download.format)
        quality = AUDIO_QUALITY_LABELS.get(download.quality, download.quality)
    else:
        codec = VIDEO_CODEC_LABELS.get(download.codec, download.codec)
        format_label = VIDEO_FORMAT_LABELS.get(download.format, download.format)
        quality = VIDEO_QUALITY_LABELS.get(download.quality, download.quality)
    speed = ytdlp.size_label(download.speed_bytes_per_second or 0)
    title = download.title or download.url
    is_long = len(title) > HISTORY_TITLE_LENGTH
    return HistoryEntry(
        can_retain=download.status not in downloads.UNRETAINABLE_STATUSES,
        codec=codec,
        completed_at=download.completed_at,
        created_at=download.created_at,
        error=download.error,
        eta=_duration_label(download.eta_seconds) if is_running else "",
        expires_at=download.expires_at,
        file_name=download.file_name,
        format=format_label,
        id=download.id,
        is_selected=is_selected,
        kind=KIND_LABELS.get(download.kind, download.kind),
        progress=download.progress_percent or 0,
        progress_label="" if download.progress_percent is None else f"{download.progress_percent}%",
        quality=quality,
        retain=download.retain,
        short_title=f"{title[:HISTORY_TITLE_LENGTH]}..." if is_long else title,
        size=ytdlp.size_label(download.file_size or 0),
        speed=f"{speed}/s" if speed and is_running else "",
        started_at=download.started_at,
        status=download.status,
        title=title,
        url=download.url,
    )


def _refresh_later(poll_id: str, callback: rx.event.EventCallback[str]) -> rx.event.EventSpec:
    """Ask the browser to refresh what it shows in a few seconds.

    The browser keeps the timer, so the refreshes stop when it closes the page.

    Args:
        poll_id: What identifies the opening of the page that schedules the refresh.
        callback: What refreshes the page: it is called with ``poll_id``.

    Returns:
        The event that makes the browser wait, then call the callback.
    """
    return rx.call_script(
        "new Promise((resolve) => setTimeout("
        f"() => resolve({json.dumps(poll_id)}), {HISTORY_REFRESH_SECONDS * 1000}))",
        callback=callback,
    )


class AuthState(rx.State):
    """The authentication state of a client.

    Attributes:
        error: The message of the last failed login, if any.
        session_token: The token of the login session, stored in a cookie.
            The browser controls its value, so it only authenticates
            when it matches a session stored in the DB.
        username: The name of the authenticated user, or an empty string.
    """

    error: str = ""
    session_token: str = rx.Cookie(
        "",
        name=auth.SESSION_COOKIE_NAME,
        max_age=auth.SESSION_TTL_SECONDS,
        same_site="strict",
        secure=_cookie_secure(),
    )
    username: str = ""

    def _get_username(self) -> str:
        """Check the session cookie against the DB, before acting for the user.

        The state alone is not enough: the session can expire, or be deleted,
        while the page is open.

        Returns:
            The name of the authenticated user, or an empty string
            after signing the client out.
        """
        username = auth.get_session_username(self.session_token) or ""
        if not username:
            self._sign_out()
        return username

    def _sign_out(self) -> None:
        """Forget the session and what the user did, in this state and in the other ones."""
        parent = self.parent_state
        if isinstance(parent, AuthState):
            # a substate: its siblings must forget the user too
            parent._sign_out()
        else:
            self.reset()

    @rx.event
    def check_session(self) -> None:
        """Check the session cookie against the DB, when the page loads."""
        self.username = auth.get_session_username(self.session_token) or ""
        if not self.username:
            self.session_token = ""

    @rx.var
    def is_authenticated(self) -> bool:
        """Whether the client is authenticated.

        Returns:
            Whether the client is authenticated.
        """
        return self.username != ""

    @rx.event
    async def login(self, form_data: dict[str, str]) -> None:
        """Authenticate the client with the credentials of the login form.

        Args:
            form_data: The fields of the login form: ``username`` and ``password``.
        """
        username = await asyncio.to_thread(
            auth.authenticate,
            str(form_data.get("username", "")),
            str(form_data.get("password", "")),
        )
        if username is None:
            self.error = LOGIN_ERROR
            return
        self.session_token = auth.create_session(username)
        self.username = username
        self.error = ""

    @rx.event
    def logout(self) -> None:
        """Delete the login session of the client, and forget what the user did."""
        auth.delete_session(self.session_token)
        # the substates too, so that the next user of the browser does not see them
        self.reset()


class DownloadState(AuthState):
    """What the user asks to download: a URL, as it is analyzed or with the quick options.

    Attributes:
        analyzed_title: The title of the analyzed video.
        analyzed_url: The analyzed URL.
        audio_formats: The audio-only formats that the analyzed URL can be downloaded in,
            the best first.
        confirmation: The message confirming that the last download started, if it did.
        download_error: Why the download of a format of the analyzed URL did not start,
            if it did not.
        file_name: The name that the user wants for the file, or an empty string
            to name it after the title of the video.
        is_analyzing: Whether an analysis is running.
        quick_audio_format: The format of a quick download of the audio.
        quick_audio_quality: The quality of a quick download of the audio.
        quick_kind: What a quick download downloads: ``audio`` (audio only) or ``video``.
        quick_video_codec: The preferred codec of a quick download of the video.
        quick_video_format: The format of a quick download of the video.
        quick_video_quality: The quality of a quick download of the video.
        request_error: Why the last analysis failed, or the last quick download
            did not start, if it did not.
        retain: Whether the user wants the file retained, instead of deleted after 1 hour.
        url: The URL that the user wants to analyze or to download.
        video_formats: The video formats that the analyzed URL can be downloaded in,
            the best first.
    """

    analyzed_title: str = ""
    analyzed_url: str = ""
    audio_formats: list[ytdlp.Format] = []
    confirmation: str = ""
    download_error: str = ""
    file_name: str = ""
    is_analyzing: bool = False
    quick_audio_format: str = ytdlp.DEFAULT_FORMAT
    quick_audio_quality: str = ytdlp.DEFAULT_QUALITY
    quick_kind: str = ytdlp.KIND_VIDEO
    quick_video_codec: str = ytdlp.DEFAULT_CODEC
    quick_video_format: str = ytdlp.DEFAULT_FORMAT
    quick_video_quality: str = ytdlp.DEFAULT_QUALITY
    request_error: str = ""
    retain: bool = False
    url: str = ""
    video_formats: list[ytdlp.Format] = []

    def _clear_messages(self) -> None:
        """Forget the outcome of the previous action of the user."""
        self.confirmation = ""
        self.download_error = ""
        self.request_error = ""

    def _confirm(self, download: downloads.Download) -> None:
        """Confirm that a download started, and get ready for the next request.

        The analysis is forgotten, and so are the URL, the name of the file,
        and its retention: another download, even of the same URL, starts from the URL.
        The quick options stay, for the next quick download.

        Args:
            download: The download that started.
        """
        video = f"'{download.title}' ({download.url})" if download.title else download.url
        self._forget_analysis()
        self.confirmation = DOWNLOAD_STARTED.format(video=video)
        self.file_name = ""
        self.retain = False
        self.url = ""

    def _forget_analysis(self) -> None:
        """Forget the analyzed URL and its formats."""
        self.analyzed_title = ""
        self.analyzed_url = ""
        self.audio_formats = []
        self.video_formats = []

    @rx.event
    async def analyze(self) -> AsyncIterator[None]:
        """List the formats that the URL can be downloaded in.

        Yields:
            Nothing, to show that the analysis is running.
        """
        self._clear_messages()
        self._forget_analysis()
        if not self._get_username():
            return
        self.is_analyzing = True
        yield
        try:
            analysis = await asyncio.to_thread(ytdlp.analyze, self.url)
        except (ValueError, ytdlp.YtdlpError) as err:
            self.request_error = str(err)
            return
        finally:
            self.is_analyzing = False
        self.analyzed_title = analysis.title
        self.analyzed_url = analysis.url
        self.audio_formats = analysis.audio_formats
        self.video_formats = analysis.video_formats

    @rx.event
    def download(self, form_data: dict[str, str]) -> None:
        """Start the download of the analyzed URL, in the format of the download form.

        The format tells its kind: no format is both a video and an audio-only one.
        The quick options do not matter: the format is downloaded as it is.

        Args:
            form_data: The fields of the download form: ``format``.
        """
        self._clear_messages()
        username = self._get_username()
        if not username:
            return
        format_id = str(form_data.get(FORMAT_FIELD, ""))
        if format_id in {fmt.id for fmt in self.audio_formats}:
            kind = ytdlp.KIND_AUDIO
        elif format_id in {fmt.id for fmt in self.video_formats}:
            kind = ytdlp.KIND_VIDEO
        else:
            self.download_error = FORMAT_ERROR
            return
        try:
            download = downloads.create(
                username,
                self.analyzed_url,
                kind,
                format_id,
                file_name=self.file_name,
                retain=self.retain,
                title=self.analyzed_title,
            )
        except ValueError as err:
            self.download_error = str(err)
            return
        downloads.start(download.id)
        self._confirm(download)

    @rx.event
    def forget_confirmation(self) -> None:
        """Forget the confirmation of the last download, when the user comes back to the view.

        The confirmation answers the request that the user just made:
        it is not shown again after the user looked at another page.
        """
        self.confirmation = ""

    @rx.var
    def has_formats(self) -> bool:
        """Whether the last analysis listed some formats.

        Returns:
            Whether there are formats to choose from.
        """
        return len(self.audio_formats) + len(self.video_formats) > 0

    @rx.event
    def quick_download(self) -> None:
        """Start the download of the URL, without analyzing it, with the quick options.

        The URL is checked by the download itself: if it cannot be downloaded,
        the download fails, as the history tells.
        """
        self._clear_messages()
        username = self._get_username()
        if not username:
            return
        is_audio = self.quick_kind == ytdlp.KIND_AUDIO
        try:
            download = downloads.create_quick(
                username,
                self.url,
                self.quick_kind,
                # an audio has no codec to prefer
                codec=ytdlp.DEFAULT_CODEC if is_audio else self.quick_video_codec,
                file_name=self.file_name,
                format=self.quick_audio_format if is_audio else self.quick_video_format,
                quality=self.quick_audio_quality if is_audio else self.quick_video_quality,
                retain=self.retain,
            )
        except ValueError as err:
            self.request_error = str(err)
            return
        downloads.start(download.id)
        self._confirm(download)

    @rx.event
    def set_file_name(self, file_name: str) -> None:
        """Keep the name that the user types for the file.

        Args:
            file_name: The name of the file.
        """
        self.file_name = file_name

    @rx.event
    def set_quick_audio_format(self, audio_format: str) -> None:
        """Keep the format that the user selects for the quick downloads of the audio.

        Args:
            audio_format: The format.
        """
        self.quick_audio_format = audio_format

    @rx.event
    def set_quick_audio_quality(self, quality: str) -> None:
        """Keep the quality that the user selects for the quick downloads of the audio.

        Args:
            quality: The quality.
        """
        self.quick_audio_quality = quality

    @rx.event
    def set_quick_kind(self, kind: str) -> None:
        """Keep what the user selects to download with the quick downloads.

        Args:
            kind: The kind: ``audio`` (audio only) or ``video``.
        """
        self.quick_kind = kind

    @rx.event
    def set_quick_video_codec(self, codec: str) -> None:
        """Keep the codec that the user selects for the quick downloads of the video.

        Args:
            codec: The codec.
        """
        self.quick_video_codec = codec

    @rx.event
    def set_quick_video_format(self, video_format: str) -> None:
        """Keep the format that the user selects for the quick downloads of the video.

        Args:
            video_format: The format.
        """
        self.quick_video_format = video_format

    @rx.event
    def set_quick_video_quality(self, quality: str) -> None:
        """Keep the quality that the user selects for the quick downloads of the video.

        Args:
            quality: The quality.
        """
        self.quick_video_quality = quality

    @rx.event
    def set_retain(self, retain: bool) -> None:
        """Keep whether the user wants the file retained.

        Args:
            retain: Whether to retain the file, instead of deleting it after 1 hour.
        """
        self.retain = retain

    @rx.event
    def set_url(self, url: str) -> None:
        """Keep the URL that the user types.

        Args:
            url: The URL.
        """
        self.url = url


class HistoryState(AuthState):
    """The downloads of the user, one page at a time, refreshed while they are shown.

    Attributes:
        delete_id: The identifier of the download that the user is asked to confirm
            the deletion of, or zero if there is none.
        delete_title: The title of the download that the user is asked to confirm
            the deletion of.
        entries: The downloads of the current page, the most recent first.
        offset: The number of downloads before the current page.
        selected_ids: The identifiers of the downloads that the user selected,
            in ascending order: all of them are downloads of the current page.
        total: The number of downloads of the user.
    """

    delete_id: int = 0
    delete_title: str = ""
    entries: list[HistoryEntry] = []
    offset: int = 0
    selected_ids: list[int] = []
    total: int = 0
    # identifies the last time the history was opened: the refreshes
    # scheduled by the previous ones carry another value, and stop
    _poll_id: str = ""

    def _file_url(self, download_id: int) -> str:
        """Get the URL that the browser asks for the file of a download.

        Args:
            download_id: The identifier of the download.

        Returns:
            The URL of the file in the REST API.
        """
        # the backend as the browser reaches it: in development, the pages are elsewhere
        backend_url = self.router.session.backend_url.rstrip("/")
        return backend_url + api.get_file_route(download_id)

    def _reload(self) -> bool:
        """Read the current page of the downloads of the user from the DB.

        If the page has no downloads anymore, because they were deleted,
        the last page that has some is read instead.
        The downloads that are not in the page anymore are not selected anymore,
        so that only downloads that the user sees can be selected.

        Returns:
            Whether the client is still authenticated.
        """
        username = self._get_username()
        if not username:
            return False
        self.total = downloads.count_for_user(username)
        if self.offset >= self.total:
            self.offset = max(0, (self.total - 1) // HISTORY_PAGE_SIZE * HISTORY_PAGE_SIZE)
        shown = downloads.list_for_user(username, limit=HISTORY_PAGE_SIZE, offset=self.offset)
        selected = set(self.selected_ids) & {download.id for download in shown}
        self.entries = [
            _history_entry(download, is_selected=download.id in selected) for download in shown
        ]
        self.selected_ids = sorted(selected)
        return True

    def _schedule_refresh(self) -> rx.event.EventSpec:
        """Ask the browser to refresh the history in a few seconds.

        Returns:
            The event that makes the browser wait, then call ``refresh``.
        """
        return _refresh_later(self._poll_id, HistoryState.refresh)

    def _select(self, download_ids: set[int]) -> None:
        """Select some downloads of the current page, and only them.

        Args:
            download_ids: The identifiers of the downloads: the ones that are not
                in the current page are ignored.
        """
        self.entries = [
            replace(entry, is_selected=entry.id in download_ids) for entry in self.entries
        ]
        self.selected_ids = sorted(entry.id for entry in self.entries if entry.is_selected)

    @rx.event
    def ask_delete(self, download_id: int) -> None:
        """Ask the user to confirm the deletion of a download.

        The download is remembered by its identifier, not by its row: the history
        is refreshed while the user answers, and the rows can move.

        Args:
            download_id: The identifier of the download.
        """
        username = self._get_username()
        if not username:
            return
        download = downloads.get(username, download_id)
        if download is None:
            self._reload()
            return
        self.delete_id = download.id
        self.delete_title = download.title or download.url

    @rx.event
    def cancel_delete(self) -> None:
        """Keep the download that the user was asked to confirm the deletion of."""
        self.delete_id = 0
        self.delete_title = ""

    @rx.event
    def confirm_delete(self) -> None:
        """Delete the download that the user confirmed the deletion of, and its file.

        If the download is running, it stops.
        """
        download_id = self.delete_id
        self.delete_id = 0
        self.delete_title = ""
        username = self._get_username()
        if not username or not download_id:
            return
        downloads.delete(username, download_id)
        self._reload()

    @rx.event
    def delete_selected(self) -> None:
        """Delete the downloads that the user selected, and their files, without asking.

        The downloads that are running stop.
        """
        username = self._get_username()
        if not username:
            return
        for download_id in self.selected_ids:
            downloads.delete(username, download_id)
        self.selected_ids = []
        self._reload()

    @rx.event
    def download_file(self, download_id: int) -> rx.event.EventSpec | None:
        """Make the browser save the file of a download, if the download still has it.

        Args:
            download_id: The identifier of the download.

        Returns:
            The event that makes the browser ask the REST API for the file, or None
            if the client was signed out, or the file is not there: e.g. it expired meanwhile.
        """
        username = self._get_username()
        if not username:
            return None
        download = downloads.get(username, download_id)
        if download is None or download.status != downloads.STATUS_COMPLETED:
            self._reload()
            return None
        return rx.download(url=rx.Var.create(self._file_url(download.id)))

    @rx.event
    def download_selected(self) -> rx.event.EventSpec | None:
        """Make the browser save the files of the downloads that the user selected.

        The selected downloads that have no file, because they did not complete
        or their file was deleted, are skipped. The selection is kept.

        Returns:
            The event that makes the browser ask the REST API for the files, or None
            if the client was signed out, or no selected download has a file.
        """
        username = self._get_username()
        if not username:
            return None
        selected = (downloads.get(username, download_id) for download_id in self.selected_ids)
        urls = [
            self._file_url(download.id)
            for download in selected
            if download is not None and download.status == downloads.STATUS_COMPLETED
        ]
        # show what happened meanwhile to the downloads that were skipped
        self._reload()
        if not urls:
            return None
        # a file is saved by opening its URL, and opening the next one in the same page
        # would stop it: every file gets a hidden frame of its own, removed afterwards
        return rx.call_script(
            f"for (const url of {json.dumps(urls)}) {{"
            " const frame = document.createElement('iframe');"
            " frame.style.display = 'none';"
            " frame.src = url;"
            " document.body.appendChild(frame);"
            f" setTimeout(() => frame.remove(), {SAVE_FRAME_SECONDS * 1000});"
            " }"
        )

    @rx.var
    def has_completed(self) -> bool:
        """Whether the current page has some completed downloads.

        Returns:
            Whether there are completed downloads to select.
        """
        return any(entry.status == downloads.STATUS_COMPLETED for entry in self.entries)

    @rx.var
    def has_entries(self) -> bool:
        """Whether the current page has some downloads.

        Returns:
            Whether there are downloads to show.
        """
        return len(self.entries) > 0

    @rx.var
    def has_failed(self) -> bool:
        """Whether the current page has some failed downloads.

        Returns:
            Whether there are failed downloads to select.
        """
        return any(entry.status == downloads.STATUS_FAILED for entry in self.entries)

    @rx.var
    def has_next_page(self) -> bool:
        """Whether there are downloads older than the ones of the current page.

        Returns:
            Whether there is a next page.
        """
        return self.offset + HISTORY_PAGE_SIZE < self.total

    @rx.var
    def has_previous_page(self) -> bool:
        """Whether there are downloads more recent than the ones of the current page.

        Returns:
            Whether there is a previous page.
        """
        return self.offset > 0

    @rx.var
    def has_selected_files(self) -> bool:
        """Whether some of the downloads that the user selected have a file to save.

        Returns:
            Whether a selected download is completed.
        """
        return any(
            entry.is_selected and entry.status == downloads.STATUS_COMPLETED
            for entry in self.entries
        )

    @rx.var
    def has_selection(self) -> bool:
        """Whether the user selected some downloads.

        Returns:
            Whether there are selected downloads.
        """
        return len(self.selected_ids) > 0

    @rx.var
    def is_all_selected(self) -> bool:
        """Whether the user selected all the downloads of the current page.

        Returns:
            Whether the page has some downloads, and all of them are selected.
        """
        return len(self.entries) > 0 and all(entry.is_selected for entry in self.entries)

    @rx.var
    def is_deleting(self) -> bool:
        """Whether the user is being asked to confirm the deletion of a download.

        Returns:
            Whether the confirmation is shown.
        """
        return self.delete_id != 0

    @rx.event
    def load(self) -> rx.event.EventSpec | None:
        """Show the most recent downloads, and keep them refreshed, when the history opens.

        Returns:
            The event that schedules the next refresh, or None if the client was signed out.
        """
        self.offset = 0
        self._poll_id = secrets.token_hex(8)
        return self._schedule_refresh() if self._reload() else None

    @rx.event
    def next_page(self) -> None:
        """Show the downloads older than the ones of the current page, if any."""
        if self.has_next_page:
            self.offset += HISTORY_PAGE_SIZE
            self._reload()

    @rx.var
    def page_label(self) -> str:
        """Which downloads the current page shows, e.g. ``21-40 of 57``.

        Returns:
            The positions of the first and the last download of the page, and the total.
        """
        return f"{self.offset + 1}-{self.offset + len(self.entries)} of {self.total}"

    @rx.event
    def previous_page(self) -> None:
        """Show the downloads more recent than the ones of the current page, if any."""
        if self.has_previous_page:
            self.offset = max(0, self.offset - HISTORY_PAGE_SIZE)
            self._reload()

    @rx.event
    def refresh(self, poll_id: str) -> rx.event.EventSpec | None:
        """Refresh the current page, when the timer of the browser expires.

        Args:
            poll_id: What identifies the opening of the history that scheduled the refresh.

        Returns:
            The event that schedules the next refresh, or None if the refreshes stop:
            the history was opened again or left meanwhile, or the client was signed out.
        """
        if poll_id != self._poll_id or self.router.url.path.rstrip("/") != HISTORY_ROUTE:
            return None
        return self._schedule_refresh() if self._reload() else None

    @rx.event
    def select(self, download_id: int, checked: bool) -> None:
        """Select a download of the current page, or clear its selection.

        Args:
            download_id: The identifier of the download.
            checked: Whether the download is selected.
        """
        selected = set(self.selected_ids) - {download_id}
        self._select(selected | {download_id} if checked else selected)

    @rx.event
    def select_all(self, checked: bool) -> None:
        """Select all the downloads of the current page, or clear the selection.

        Args:
            checked: Whether the downloads are selected.
        """
        self._select({entry.id for entry in self.entries} if checked else set())

    @rx.event
    def select_status(self, status: str) -> None:
        """Select the downloads of the current page that have a status, and only them.

        Args:
            status: The status, e.g. ``completed`` or ``failed``.
        """
        self._select({entry.id for entry in self.entries if entry.status == status})

    @rx.event
    def set_retain(self, download_id: int, retain: bool) -> None:
        """Change whether the file of a download of the user is retained.

        Args:
            download_id: The identifier of the download.
            retain: Whether the file is retained, instead of being deleted after 1 hour.
        """
        username = self._get_username()
        if not username:
            return
        # the download failed, or its file was deleted, meanwhile: the history shows it
        with contextlib.suppress(downloads.NotRetainableError):
            downloads.set_retain(username, download_id, retain)
        self._reload()


class InfoState(AuthState):
    """The details of a download of the user, refreshed while they are shown.

    Attributes:
        entries: The download, alone; or nothing if it was not loaded yet,
            it does not exist, or it is the one of another user.
        is_loaded: Whether the download was looked for.
    """

    entries: list[HistoryEntry] = []
    is_loaded: bool = False
    # identifies the last time the page was opened: the refreshes
    # scheduled by the previous ones carry another value, and stop
    _poll_id: str = ""

    def _get_download_id(self) -> int | None:
        """Get the identifier of the download from the path of the page, ``/downloads/<id>``.

        Returns:
            The identifier, or None if the page is not the one of a download.
        """
        route, _, download_id = self.router.url.path.rstrip("/").rpartition("/")
        return int(download_id) if route == INFO_ROUTE and download_id.isdecimal() else None

    def _reload(self) -> bool:
        """Read the download of the page from the DB.

        Returns:
            Whether the client is still authenticated.
        """
        username = self._get_username()
        if not username:
            return False
        download_id = self._get_download_id()
        download = None if download_id is None else downloads.get(username, download_id)
        self.entries = [] if download is None else [_history_entry(download)]
        self.is_loaded = True
        return True

    @rx.event
    def delete(self) -> rx.event.EventSpec | None:
        """Delete the download of the page, and its file, then go back to the history.

        Returns:
            The event that opens the history, or None if the client was signed out.
        """
        username = self._get_username()
        if not username:
            return None
        download_id = self._get_download_id()
        if download_id is not None:
            downloads.delete(username, download_id)
        self.entries = []
        return rx.redirect(HISTORY_ROUTE)

    @rx.var
    def is_missing(self) -> bool:
        """Whether the download was looked for, and not found.

        Returns:
            Whether there is no download to show.
        """
        return self.is_loaded and not self.entries

    @rx.event
    def load(self) -> rx.event.EventSpec | None:
        """Show the download, and keep it refreshed, when its page opens.

        Returns:
            The event that schedules the next refresh, or None if the client was signed out.
        """
        self.entries = []
        self.is_loaded = False
        self._poll_id = secrets.token_hex(8)
        return _refresh_later(self._poll_id, InfoState.refresh) if self._reload() else None

    @rx.event
    def refresh(self, poll_id: str) -> rx.event.EventSpec | None:
        """Refresh the download, when the timer of the browser expires.

        Args:
            poll_id: What identifies the opening of the page that scheduled the refresh.

        Returns:
            The event that schedules the next refresh, or None if the refreshes stop:
            the page was opened again or left meanwhile, or the client was signed out.
        """
        if poll_id != self._poll_id or self._get_download_id() is None:
            return None
        return _refresh_later(self._poll_id, InfoState.refresh) if self._reload() else None
