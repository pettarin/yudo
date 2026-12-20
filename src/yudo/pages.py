"""Pages and components of the yudo Web application.

:copyright: Copyright (C) 2026 Alberto Pettarin
:license: GNU General Public License v3.0 (see the LICENSE file for details)
"""

from typing import Literal

import reflex as rx

from yudo import state, ytdlp
from yudo.state import AuthState, DownloadState

APP_NAME = "yudo"
DIALOG_WIDTH = "22em"
FILE_NAME_INPUT_ID = "file-name"
FORMATS_MAX_HEIGHT = "22em"
PAGE_WIDTH = "46em"
PASSWORD_INPUT_ID = "password"
URL_INPUT_ID = "url"
USERNAME_INPUT_ID = "username"


def _callout(
    message: str,
    color_scheme: Literal["green", "red"],
    icon: str,
    role: Literal["alert", "status"],
) -> rx.Component:
    """Show a message, unless it is empty.

    Args:
        message: The message.
        color_scheme: The color of the callout.
        icon: The name of the icon of the callout.
        role: The ARIA role of the callout.

    Returns:
        The callout, or nothing if the message is empty.
    """
    return rx.cond(
        message != "",
        rx.callout(message, color_scheme=color_scheme, icon=icon, role=role, width="100%"),
    )


def _field(label: str, control_id: str, control: rx.Component) -> rx.Component:
    """Put a label above a form control.

    Args:
        label: The text of the label.
        control_id: The id of the form control.
        control: The form control.

    Returns:
        The label and the form control.
    """
    return rx.vstack(
        rx.el.label(rx.text(label, as_="span", size="2", weight="medium"), html_for=control_id),
        control,
        spacing="1",
        width="100%",
    )


def analysis_form() -> rx.Component:
    """Create the form asking for the URL to analyze, and for the kind of its formats.

    Returns:
        The form.
    """
    return rx.card(
        rx.form(
            rx.vstack(
                _field(
                    "URL of the video",
                    URL_INPUT_ID,
                    rx.input(
                        auto_focus=True,
                        id=URL_INPUT_ID,
                        name=state.URL_FIELD,
                        placeholder="https://www.youtube.com/watch?v=...",
                        required=True,
                        type="url",
                        width="100%",
                    ),
                ),
                rx.radio_group.root(
                    rx.flex(
                        rx.radio_group.item("Video", value=ytdlp.KIND_VIDEO),
                        rx.radio_group.item("Audio only", value=ytdlp.KIND_AUDIO),
                        spacing="4",
                    ),
                    aria_label="What to download",
                    default_value=ytdlp.KIND_VIDEO,
                    name=state.KIND_FIELD,
                ),
                rx.button("Analyze", loading=DownloadState.is_analyzing, type="submit"),
                _callout(DownloadState.analysis_error, "red", "triangle_alert", "alert"),
                spacing="4",
            ),
            on_submit=DownloadState.analyze,
        ),
        size="3",
        width="100%",
    )


def download_form() -> rx.Component:
    """Create the form asking for the format to download, the file name, and the retention.

    Returns:
        The form.
    """
    return rx.card(
        rx.form(
            rx.vstack(
                rx.heading(DownloadState.analyzed_title, as_="h2", size="4"),
                rx.text(
                    rx.cond(
                        DownloadState.analyzed_kind == ytdlp.KIND_AUDIO,
                        "Audio-only formats",
                        "Video formats",
                    ),
                    ", the best quality first",
                    color_scheme="gray",
                    size="2",
                ),
                rx.scroll_area(
                    rx.radio_group.root(
                        rx.foreach(
                            DownloadState.formats,
                            lambda fmt: rx.radio_group.item(fmt.label, value=fmt.id),
                        ),
                        aria_label="Format",
                        name=state.FORMAT_FIELD,
                        required=True,
                    ),
                    max_height=FORMATS_MAX_HEIGHT,
                    scrollbars="vertical",
                    type="auto",
                ),
                _field(
                    "File name (optional)",
                    FILE_NAME_INPUT_ID,
                    rx.input(
                        id=FILE_NAME_INPUT_ID,
                        max_length=ytdlp.FILE_NAME_MAX_LENGTH,
                        name=state.FILE_NAME_FIELD,
                        placeholder="Leave blank to use the title of the video",
                        width="100%",
                    ),
                ),
                rx.checkbox(
                    "Retain the file (otherwise it is deleted 1 hour after the download)",
                    name=state.RETAIN_FIELD,
                ),
                rx.button("Download", type="submit"),
                _callout(DownloadState.download_error, "red", "triangle_alert", "alert"),
                _callout(DownloadState.confirmation, "green", "circle_check", "status"),
                spacing="4",
            ),
            on_submit=DownloadState.download,
        ),
        size="3",
        width="100%",
    )


def header() -> rx.Component:
    """Create the header of the view shown to an authenticated user.

    Returns:
        The header.
    """
    return rx.flex(
        rx.heading(APP_NAME, size="7"),
        rx.spacer(),
        rx.text("Signed in as ", rx.text.strong(AuthState.username), size="2"),
        rx.button("Sign out", on_click=AuthState.logout, variant="soft"),
        align="center",
        spacing="4",
        width="100%",
    )


def home() -> rx.Component:
    """Create the view shown to an authenticated user: analyze a URL, then download it.

    Returns:
        The view.
    """
    return rx.center(
        rx.vstack(
            header(),
            analysis_form(),
            rx.cond(DownloadState.has_formats, download_form()),
            max_width=PAGE_WIDTH,
            padding="4",
            spacing="5",
            width="100%",
        ),
    )


def index() -> rx.Component:
    """Create the main page: the login dialog, until the user is authenticated.

    Returns:
        The page.
    """
    return rx.cond(
        AuthState.is_hydrated,
        rx.cond(AuthState.is_authenticated, home(), login_dialog()),
        rx.center(rx.spinner(size="3"), min_height="100vh"),
    )


def login_dialog() -> rx.Component:
    """Create the dialog asking for the username and the password.

    Returns:
        The dialog.
    """
    return rx.center(
        rx.card(
            rx.form(
                rx.vstack(
                    rx.heading(APP_NAME, size="7"),
                    rx.text("Sign in to continue", color_scheme="gray", size="2"),
                    rx.cond(
                        AuthState.error != "",
                        rx.callout(
                            AuthState.error,
                            color_scheme="red",
                            icon="triangle_alert",
                            role="alert",
                            width="100%",
                        ),
                    ),
                    _field(
                        "Username",
                        USERNAME_INPUT_ID,
                        rx.input(
                            auto_capitalize="none",
                            auto_complete="username",
                            auto_focus=True,
                            id=USERNAME_INPUT_ID,
                            name=USERNAME_INPUT_ID,
                            required=True,
                            width="100%",
                        ),
                    ),
                    _field(
                        "Password",
                        PASSWORD_INPUT_ID,
                        rx.input(
                            auto_complete="current-password",
                            id=PASSWORD_INPUT_ID,
                            name=PASSWORD_INPUT_ID,
                            required=True,
                            type="password",
                            width="100%",
                        ),
                    ),
                    rx.button("Sign in", type="submit", width="100%"),
                    spacing="4",
                ),
                on_submit=AuthState.login,
            ),
            size="4",
            width=DIALOG_WIDTH,
            max_width="90vw",
        ),
        min_height="100vh",
    )
