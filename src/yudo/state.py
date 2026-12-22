"""State of the yudo Web application.

:copyright: Copyright (C) 2026 Alberto Pettarin
:license: GNU General Public License v3.0 (see the LICENSE file for details)
"""

import asyncio
import json
import os
import secrets
from collections.abc import AsyncIterator

import reflex as rx

from yudo import api, auth, downloads, ytdlp

COOKIE_SECURE_ENV_VAR = "YUDO_COOKIE_SECURE"
DOWNLOAD_STARTED = (
    "Download of {video} started in background. Check the History page for its progress."
)
FORMAT_ERROR = "Select one of the formats."
FORMAT_FIELD = "format"
HISTORY_PAGE_SIZE = 20
HISTORY_REFRESH_SECONDS = 3
HISTORY_ROUTE = "/history"
HOME_ROUTE = "/"
LOGIN_ERROR = "Invalid username or password."
TRUE_VALUES = frozenset({"1", "on", "true", "yes"})


def _cookie_secure() -> bool:
    """Check whether the session cookie must be sent over HTTPS only.

    Returns:
        Whether the YUDO_COOKIE_SECURE environment variable is set to a true value.
    """
    return os.environ.get(COOKIE_SECURE_ENV_VAR, "").strip().lower() in TRUE_VALUES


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
        entries: The downloads of the current page, the most recent first.
        offset: The number of downloads before the current page.
        total: The number of downloads of the user.
    """

    entries: list[downloads.Download] = []
    offset: int = 0
    total: int = 0
    # identifies the last time the history was opened: the refreshes
    # scheduled by the previous ones carry another value, and stop
    _poll_id: str = ""

    def _reload(self) -> bool:
        """Read the current page of the downloads of the user from the DB.

        Returns:
            Whether the client is still authenticated.
        """
        username = self._get_username()
        if not username:
            return False
        self.total = downloads.count_for_user(username)
        self.entries = downloads.list_for_user(
            username, limit=HISTORY_PAGE_SIZE, offset=self.offset
        )
        return True

    def _schedule_refresh(self) -> rx.event.EventSpec:
        """Ask the browser to refresh the history in a few seconds.

        The browser keeps the timer, so the refreshes stop when it closes the page.

        Returns:
            The event that makes the browser wait, then call ``refresh``.
        """
        return rx.call_script(
            "new Promise((resolve) => setTimeout("
            f"() => resolve({json.dumps(self._poll_id)}), {HISTORY_REFRESH_SECONDS * 1000}))",
            callback=HistoryState.refresh,
        )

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
        # the backend as the browser reaches it: in development, the pages are elsewhere
        backend_url = self.router.session.backend_url.rstrip("/")
        return rx.download(url=rx.Var.create(backend_url + api.get_file_route(download.id)))

    @rx.var
    def has_entries(self) -> bool:
        """Whether the current page has some downloads.

        Returns:
            Whether there are downloads to show.
        """
        return len(self.entries) > 0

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
            poll_id: The identifier of the opening of the history that scheduled the refresh.

        Returns:
            The event that schedules the next refresh, or None if the refreshes stop:
            the history was opened again or left meanwhile, or the client was signed out.
        """
        if poll_id != self._poll_id or self.router.url.path.rstrip("/") != HISTORY_ROUTE:
            return None
        return self._schedule_refresh() if self._reload() else None
