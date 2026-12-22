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
FILE_NAME_FIELD = "file_name"
FORMAT_ERROR = "Select one of the formats."
FORMAT_FIELD = "format"
HISTORY_PAGE_SIZE = 20
HISTORY_REFRESH_SECONDS = 3
HISTORY_ROUTE = "/history"
HOME_ROUTE = "/"
LOGIN_ERROR = "Invalid username or password."
RETAIN_FIELD = "retain"
TRUE_VALUES = frozenset({"1", "on", "true", "yes"})
URL_FIELD = "url"
URL_INPUT_ID = "url"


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
    """The analysis of a URL, and the downloads started from it.

    Attributes:
        analysis_error: Why the last analysis failed, if it did.
        analyzed_title: The title of the analyzed video.
        analyzed_url: The analyzed URL.
        audio_formats: The audio-only formats that the analyzed URL can be downloaded in,
            the best first.
        confirmation: The message confirming that the last download started, if it did.
        download_error: Why the last download did not start, if it did not.
        is_analyzing: Whether an analysis is running.
        video_formats: The video formats that the analyzed URL can be downloaded in,
            the best first.
    """

    analysis_error: str = ""
    analyzed_title: str = ""
    analyzed_url: str = ""
    audio_formats: list[ytdlp.Format] = []
    confirmation: str = ""
    download_error: str = ""
    is_analyzing: bool = False
    video_formats: list[ytdlp.Format] = []

    @rx.event
    async def analyze(self, form_data: dict[str, str]) -> AsyncIterator[None]:
        """List the formats that the URL of the analysis form can be downloaded in.

        Args:
            form_data: The fields of the analysis form: ``url``.

        Yields:
            Nothing, to show that the analysis is running.
        """
        self.analysis_error = ""
        self.analyzed_title = ""
        self.analyzed_url = ""
        self.audio_formats = []
        self.confirmation = ""
        self.download_error = ""
        self.video_formats = []
        if not self._get_username():
            return
        self.is_analyzing = True
        yield
        try:
            analysis = await asyncio.to_thread(ytdlp.analyze, str(form_data.get(URL_FIELD, "")))
        except (ValueError, ytdlp.YtdlpError) as err:
            self.analysis_error = str(err)
            return
        finally:
            self.is_analyzing = False
        self.analyzed_title = analysis.title
        self.analyzed_url = analysis.url
        self.audio_formats = analysis.audio_formats
        self.video_formats = analysis.video_formats

    @rx.event
    def download(self, form_data: dict[str, str]) -> rx.event.EventSpec | None:
        """Start the download of the analyzed URL, in the format of the download form.

        The format tells its kind: no format is both a video and an audio-only one.
        Once the download started, the analysis is forgotten: another download,
        even of the same URL, needs another analysis.

        Args:
            form_data: The fields of the download form: ``format``,
                ``file_name`` (optional), and ``retain`` (present if checked).

        Returns:
            The event that makes the browser clear the URL of the analysis form,
            or None if the download did not start.
        """
        self.confirmation = ""
        self.download_error = ""
        username = self._get_username()
        if not username:
            return None
        format_id = str(form_data.get(FORMAT_FIELD, ""))
        if format_id in {fmt.id for fmt in self.audio_formats}:
            kind = ytdlp.KIND_AUDIO
        elif format_id in {fmt.id for fmt in self.video_formats}:
            kind = ytdlp.KIND_VIDEO
        else:
            self.download_error = FORMAT_ERROR
            return None
        try:
            download = downloads.create(
                username,
                self.analyzed_url,
                kind,
                format_id,
                file_name=str(form_data.get(FILE_NAME_FIELD, "")),
                retain=str(form_data.get(RETAIN_FIELD, "")).strip().lower() in TRUE_VALUES,
                title=self.analyzed_title,
            )
        except ValueError as err:
            self.download_error = str(err)
            return None
        downloads.start(download.id)
        url = self.analyzed_url
        video = f"'{self.analyzed_title}' ({url})" if self.analyzed_title else url
        self.analyzed_title = ""
        self.analyzed_url = ""
        self.audio_formats = []
        self.confirmation = DOWNLOAD_STARTED.format(video=video)
        self.video_formats = []
        return rx.set_value(URL_INPUT_ID, "")

    @rx.var
    def has_formats(self) -> bool:
        """Whether the last analysis listed some formats.

        Returns:
            Whether there are formats to choose from.
        """
        return len(self.audio_formats) + len(self.video_formats) > 0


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
