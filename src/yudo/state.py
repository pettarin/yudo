"""State of the yudo Web application.

:copyright: Copyright (C) 2026 Alberto Pettarin
:license: GNU General Public License v3.0 (see the LICENSE file for details)
"""

import asyncio
import os

import reflex as rx

from yudo import auth

COOKIE_SECURE_ENV_VAR = "YUDO_COOKIE_SECURE"
LOGIN_ERROR = "Invalid username or password."
SESSION_COOKIE_NAME = "yudo_session"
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
        """Delete the login session of the client."""
        auth.delete_session(self.session_token)
        self.session_token = ""
        self.username = ""
        self.error = ""
