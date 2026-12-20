"""Pages and components of the yudo Web application.

:copyright: Copyright (C) 2026 Alberto Pettarin
:license: GNU General Public License v3.0 (see the LICENSE file for details)
"""

import reflex as rx

from yudo.state import AuthState

APP_NAME = "yudo"
DIALOG_WIDTH = "22em"
PASSWORD_INPUT_ID = "password"
USERNAME_INPUT_ID = "username"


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


def home() -> rx.Component:
    """Create the view shown to an authenticated user.

    Returns:
        The view.
    """
    return rx.center(
        rx.vstack(
            rx.heading(APP_NAME, size="8"),
            rx.text("Signed in as ", rx.text.strong(AuthState.username)),
            rx.button("Sign out", on_click=AuthState.logout, variant="soft"),
            align="center",
            spacing="4",
        ),
        min_height="100vh",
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
