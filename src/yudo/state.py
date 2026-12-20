"""State of the yudo Web application.

:copyright: Copyright (C) 2026 Alberto Pettarin
:license: GNU General Public License v3.0 (see the LICENSE file for details)
"""

import asyncio
import os
from collections.abc import AsyncIterator

import reflex as rx

from yudo import auth, downloads, ytdlp

COOKIE_SECURE_ENV_VAR = "YUDO_COOKIE_SECURE"
DOWNLOAD_STARTED = "Download started in background: "
FILE_NAME_FIELD = "file_name"
FORMAT_ERROR = "Select one of the formats."
FORMAT_FIELD = "format"
KIND_FIELD = "kind"
LOGIN_ERROR = "Invalid username or password."
RETAIN_FIELD = "retain"
SESSION_COOKIE_NAME = "yudo_session"
TRUE_VALUES = frozenset({"1", "on", "true", "yes"})
URL_FIELD = "url"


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
        name=SESSION_COOKIE_NAME,
        max_age=auth.SESSION_TTL_SECONDS,
        same_site="strict",
        secure=_cookie_secure(),
    )
    username: str = ""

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
        analyzed_kind: The kind of the listed formats: ``audio`` (audio only) or ``video``.
        analyzed_title: The title of the analyzed video.
        analyzed_url: The analyzed URL.
        confirmation: The message confirming that the last download started, if it did.
        download_error: Why the last download did not start, if it did not.
        formats: The formats that the analyzed URL can be downloaded in, the best first.
        is_analyzing: Whether an analysis is running.
    """

    analysis_error: str = ""
    analyzed_kind: str = ""
    analyzed_title: str = ""
    analyzed_url: str = ""
    confirmation: str = ""
    download_error: str = ""
    formats: list[ytdlp.Format] = []
    is_analyzing: bool = False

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
            self.session_token = ""
            self.username = ""
            self.reset()
        return username

    @rx.event
    async def analyze(self, form_data: dict[str, str]) -> AsyncIterator[None]:
        """List the formats that the URL of the analysis form can be downloaded in.

        Args:
            form_data: The fields of the analysis form: ``url`` and ``kind``.

        Yields:
            Nothing, to show that the analysis is running.
        """
        self.analysis_error = ""
        self.analyzed_kind = ""
        self.analyzed_title = ""
        self.analyzed_url = ""
        self.confirmation = ""
        self.download_error = ""
        self.formats = []
        if not self._get_username():
            return
        self.is_analyzing = True
        yield
        try:
            analysis = await asyncio.to_thread(
                ytdlp.analyze,
                str(form_data.get(URL_FIELD, "")),
                str(form_data.get(KIND_FIELD, "")),
            )
        except (ValueError, ytdlp.YtdlpError) as err:
            self.analysis_error = str(err)
            return
        finally:
            self.is_analyzing = False
        self.analyzed_kind = analysis.kind
        self.analyzed_title = analysis.title
        self.analyzed_url = analysis.url
        self.formats = analysis.formats

    @rx.event
    def download(self, form_data: dict[str, str]) -> None:
        """Start the download of the analyzed URL, in the format of the download form.

        Args:
            form_data: The fields of the download form: ``format``,
                ``file_name`` (optional), and ``retain`` (present if checked).
        """
        self.confirmation = ""
        self.download_error = ""
        username = self._get_username()
        if not username:
            return
        format_id = str(form_data.get(FORMAT_FIELD, ""))
        if format_id not in {fmt.id for fmt in self.formats}:
            self.download_error = FORMAT_ERROR
            return
        try:
            download = downloads.create(
                username,
                self.analyzed_url,
                self.analyzed_kind,
                format_id,
                file_name=str(form_data.get(FILE_NAME_FIELD, "")),
                retain=str(form_data.get(RETAIN_FIELD, "")).strip().lower() in TRUE_VALUES,
                title=self.analyzed_title,
            )
        except ValueError as err:
            self.download_error = str(err)
            return
        downloads.start(download.id)
        self.confirmation = DOWNLOAD_STARTED + self.analyzed_title

    @rx.var
    def has_formats(self) -> bool:
        """Whether the last analysis listed some formats.

        Returns:
            Whether there are formats to choose from.
        """
        return len(self.formats) > 0
