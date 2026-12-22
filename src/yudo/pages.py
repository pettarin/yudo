"""Pages and components of the yudo Web application.

:copyright: Copyright (C) 2026 Alberto Pettarin
:license: GNU General Public License v3.0 (see the LICENSE file for details)
"""

from typing import Literal

import reflex as rx

from yudo import downloads, state, ytdlp
from yudo.state import (
    AUDIO_FORMAT_LABELS,
    AUDIO_QUALITY_LABELS,
    KIND_LABELS,
    VIDEO_CODEC_LABELS,
    VIDEO_FORMAT_LABELS,
    VIDEO_QUALITY_LABELS,
    AuthState,
    DownloadState,
    HistoryEntry,
    HistoryState,
    InfoState,
)

APP_NAME = "yudo"
# an audio has no codec to prefer
AUDIO_CODEC_LABELS = {"auto": "Auto"}
CODEC_SELECT_ID = "codec"
DIALOG_WIDTH = "22em"
FILE_NAME_INPUT_ID = "file-name"
FORMATS_MAX_HEIGHT = "22em"
FORMATS_SCROLLBAR_GUTTER = "1em"
FORMAT_SELECT_ID = "format"
HISTORY_TITLE = "History"
HISTORY_WIDTH = "90em"
ICON_SIZE = 16
INFO_TITLE = "Download"
KIND_SELECT_ID = "kind"
# shown in place of what is unknown, or does not apply
MISSING = "—"
PAGE_WIDTH = "46em"
PASSWORD_INPUT_ID = "password"
PROGRESS_WIDTH = "6em"
QUALITY_SELECT_ID = "quality"
URL_INPUT_ID = "url"
USERNAME_INPUT_ID = "username"


def _action(
    label: str,
    icon: str,
    on_click: rx.event.EventSpec,
    *,
    color_scheme: Literal["red"] | None = None,
    disabled: bool | rx.Var[bool] = False,
) -> rx.Component:
    """Create the button of an action on a download, shown as an icon.

    Args:
        label: What the button does: its accessible name, and its tooltip.
        icon: The name of the icon.
        on_click: What the button does.
        color_scheme: The color of the button, or None for the one of the application.
        disabled: Whether the action is not available.

    Returns:
        The button.
    """
    return rx.tooltip(
        rx.icon_button(
            _icon(icon),
            aria_label=label,
            color_scheme=color_scheme,
            disabled=disabled,
            on_click=on_click,
            variant="ghost",
        ),
        content=label,
    )


def _action_link(
    label: str, icon: str, href: str | rx.Var[str], *, is_external: bool
) -> rx.Component:
    """Create the link of an action on a download, shown as an icon, like a button.

    Args:
        label: Where the link goes: its accessible name, and its tooltip.
        icon: The name of the icon.
        href: Where the link goes.
        is_external: Whether the link opens in a new tab of the browser.

    Returns:
        The link.
    """
    return rx.tooltip(
        rx.icon_button(
            rx.link(
                _icon(icon),
                aria_label=label,
                href=href,
                is_external=is_external,
            ),
            as_child=True,
            variant="ghost",
        ),
        content=label,
    )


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


def _icon(name: str) -> rx.Component:
    """Create an icon, as large as the text around it.

    Args:
        name: The name of the icon.

    Returns:
        The icon.
    """
    return rx.lucide.Icon.create(name, size=ICON_SIZE)


def _info_item(label: str | rx.Var[str], value: str | rx.Var | rx.Component) -> rx.Component:
    """Create an item of the details of a download.

    Args:
        label: What the item is.
        value: The value of the item.

    Returns:
        The item.
    """
    return rx.data_list.item(
        rx.data_list.label(label, min_width="8em"),
        rx.data_list.value(value, overflow_wrap="anywhere"),
    )


def _local_time(timestamp: rx.Var[int | None]) -> rx.Var[str]:
    """Format a time in the time zone and in the language of the browser.

    Args:
        timestamp: The time, in seconds since the epoch.

    Returns:
        The date and the time, as the browser writes them.
    """
    return rx.Var(
        f"new Date({timestamp!s} * 1000).toLocaleString()",
        _var_data=timestamp._get_all_var_data(),
    ).to(str)


def _option(
    label: str,
    select_id: str,
    value: str,
    on_change: rx.event.EventCallback[str],
    labels: dict[str, str],
) -> rx.Component:
    """Create a select of the options of the quick downloads, with its label on the left.

    Args:
        label: The text of the label.
        select_id: The id of the select.
        value: The selected option.
        on_change: What keeps the option that the user selects.
        labels: The labels of the options, in the order of the select:
            a select with one option is disabled.

    Returns:
        The label and the select, joined.
    """
    return rx.flex(
        rx.el.label(
            label,
            html_for=select_id,
            style={
                "align_items": "center",
                "background_color": "var(--gray-a3)",
                "border_radius": "var(--radius-2) 0 0 var(--radius-2)",
                "box_shadow": "inset 0 0 0 1px var(--gray-a7)",
                "display": "flex",
                "font_size": "var(--font-size-2)",
                "padding": "0 var(--space-3)",
            },
        ),
        rx.select.root(
            rx.select.trigger(
                border_radius="0 var(--radius-2) var(--radius-2) 0",
                flex="1",
                id=select_id,
                min_width="0",
            ),
            rx.select.content(
                *[rx.select.item(text, value=option) for option, text in labels.items()]
            ),
            disabled=len(labels) == 1,
            on_change=on_change,
            value=value,
        ),
        width="100%",
    )


def _page(view: rx.Component) -> rx.Component:
    """Create a page: the login dialog, until the user is authenticated.

    Args:
        view: What the page shows to an authenticated user.

    Returns:
        The page.
    """
    return rx.cond(
        AuthState.is_hydrated,
        rx.cond(AuthState.is_authenticated, view, login_dialog()),
        rx.center(rx.spinner(size="3"), min_height="100vh"),
    )


def _time(timestamp: rx.Var[int | None]) -> rx.Var[str]:
    """Format a time that can be unknown, in the time zone and in the language of the browser.

    Args:
        timestamp: The time, in seconds since the epoch, or None.

    Returns:
        The date and the time, as the browser writes them, or a dash.
    """
    return rx.cond(timestamp, _local_time(timestamp), MISSING)


def _value(value: rx.Var[str]) -> rx.Var[str]:
    """Show a detail of a download that can be unknown, or not apply.

    Args:
        value: The detail, or an empty string.

    Returns:
        The detail, or a dash.
    """
    return rx.cond(value != "", value, MISSING)


def delete_dialog() -> rx.Component:
    """Create the dialog that asks to confirm the deletion of a download of the history.

    Returns:
        The dialog, shown while the user is asked.
    """
    return rx.alert_dialog.root(
        rx.alert_dialog.content(
            rx.alert_dialog.title("Delete the download?"),
            rx.alert_dialog.description(
                "The download of '",
                HistoryState.delete_title,
                "' is removed from the history, and its file is deleted. "
                "If it is still running, it is stopped.",
                overflow_wrap="anywhere",
                size="2",
            ),
            rx.flex(
                rx.button(
                    "Cancel",
                    color_scheme="gray",
                    on_click=HistoryState.cancel_delete,
                    variant="soft",
                ),
                rx.button("Delete", color_scheme="red", on_click=HistoryState.confirm_delete),
                justify="end",
                margin_top="1em",
                spacing="3",
            ),
        ),
        # e.g. the Escape key
        on_open_change=HistoryState.cancel_delete,
        open=HistoryState.is_deleting,
    )


def download_form() -> rx.Component:
    """Create the form asking for the format to download, among the ones of the analyzed URL.

    Returns:
        The form, with a panel of the video formats and one of the audio-only formats:
        only one format can be chosen, in either panel. The name of the file
        and its retention are the ones of the request form.
    """
    return rx.card(
        rx.form(
            rx.vstack(
                rx.heading(DownloadState.analyzed_title, as_="h2", size="4"),
                # one group for both the panels, so that only one format can be chosen
                rx.radio_group.root(
                    rx.grid(
                        formats_panel(
                            "Video",
                            DownloadState.video_formats,
                            "No video format is available.",
                        ),
                        formats_panel(
                            "Audio",
                            DownloadState.audio_formats,
                            "No audio format is available.",
                        ),
                        columns=rx.breakpoints(initial="1", sm="2"),
                        spacing="4",
                        width="100%",
                    ),
                    aria_label="Format",
                    name=state.FORMAT_FIELD,
                    required=True,
                    width="100%",
                ),
                rx.button("Download selected format", type="submit"),
                _callout(DownloadState.download_error, "red", "triangle_alert", "alert"),
                spacing="4",
            ),
            on_submit=DownloadState.download,
        ),
        size="3",
        width="100%",
    )


def format_option(fmt: rx.vars.ObjectVar[ytdlp.Format]) -> rx.Component:
    """Create the option of a format, in a panel of the download form.

    Args:
        fmt: The format.

    Returns:
        The radio button of the format, described in two rows: its identifier
        and what tells its quality, then the details of its file.
    """
    return rx.radio_group.item(
        rx.text(
            rx.text("[", fmt.id, "] ", fmt.summary, as_="span", display="block"),
            rx.text(fmt.details, as_="span", color_scheme="gray", display="block", size="1"),
            as_="span",
        ),
        value=fmt.id,
    )


def formats_panel(title: str, formats: list[ytdlp.Format], empty_message: str) -> rx.Component:
    """Create a panel of the download form, listing the formats of a kind.

    Args:
        title: The title of the panel.
        formats: The formats of the kind, the best first.
        empty_message: What the panel says when there is no format of the kind.

    Returns:
        The panel, to be put in the radio group of the download form.
    """
    return rx.card(
        rx.vstack(
            rx.heading(title, as_="h3", size="3"),
            rx.cond(
                formats,
                rx.scroll_area(
                    rx.vstack(
                        rx.foreach(formats, format_option),
                        # the scrollbar is drawn over the right edge of the list
                        padding_right=FORMATS_SCROLLBAR_GUTTER,
                        spacing="2",
                    ),
                    max_height=FORMATS_MAX_HEIGHT,
                    scrollbars="vertical",
                    type="auto",
                ),
                rx.text(empty_message, color_scheme="gray", size="2"),
            ),
            spacing="3",
        ),
        width="100%",
    )


def header(nav_label: str, nav_route: str) -> rx.Component:
    """Create the header of a view shown to an authenticated user.

    Args:
        nav_label: The label of the button that opens the other view.
        nav_route: The route of the other view.

    Returns:
        The header.
    """
    return rx.flex(
        rx.heading(APP_NAME, size="7"),
        rx.spacer(),
        rx.text("Signed in as ", rx.text.strong(AuthState.username), size="2"),
        rx.button(nav_label, on_click=rx.redirect(nav_route), variant="soft"),
        rx.button("Sign out", on_click=AuthState.logout, variant="soft"),
        align="center",
        spacing="4",
        width="100%",
    )


def history() -> rx.Component:
    """Create the view of the downloads of the user, the most recent first.

    Returns:
        The view, which loads the downloads when it is shown.
    """
    return rx.center(
        rx.vstack(
            header("New download", state.HOME_ROUTE),
            rx.flex(
                rx.heading(HISTORY_TITLE, as_="h2", size="5"),
                rx.spacer(),
                rx.button(
                    _icon("circle-x"),
                    "Select Failed",
                    disabled=~HistoryState.has_failed,
                    on_click=HistoryState.select_status(downloads.STATUS_FAILED),
                    variant="outline",
                ),
                rx.button(
                    _icon("circle-check"),
                    "Select Completed",
                    disabled=~HistoryState.has_completed,
                    on_click=HistoryState.select_status(downloads.STATUS_COMPLETED),
                    variant="outline",
                ),
                rx.button(
                    _icon("download"),
                    "Download Selected",
                    disabled=~HistoryState.has_selected_files,
                    on_click=HistoryState.download_selected,
                    variant="soft",
                ),
                rx.button(
                    _icon("trash-2"),
                    "Delete Selected",
                    color_scheme="red",
                    disabled=~HistoryState.has_selection,
                    on_click=HistoryState.delete_selected,
                    variant="soft",
                ),
                align="center",
                spacing="3",
                width="100%",
                # on a narrow window, the buttons go below the title
                wrap="wrap",
            ),
            rx.cond(
                HistoryState.has_entries,
                rx.table.root(
                    rx.table.header(
                        rx.table.row(
                            rx.table.column_header_cell(
                                rx.checkbox(
                                    aria_label="Select all the downloads of the page",
                                    checked=HistoryState.is_all_selected,
                                    on_change=HistoryState.select_all,
                                ),
                            ),
                            *[
                                rx.table.column_header_cell(title, white_space="nowrap")
                                for title in (
                                    "ID",
                                    "Video",
                                    "Status",
                                    "Type",
                                    "Codec / Format / Quality",
                                    "File Size",
                                    "Retain",
                                    "Actions",
                                    "Speed",
                                    "ETA",
                                )
                            ],
                        ),
                    ),
                    rx.table.body(rx.foreach(HistoryState.entries, history_row)),
                    size="1",
                    variant="surface",
                    width="100%",
                ),
                rx.text("No downloads yet.", color_scheme="gray"),
            ),
            rx.cond(
                HistoryState.has_previous_page | HistoryState.has_next_page,
                rx.flex(
                    rx.button(
                        "Newer",
                        disabled=~HistoryState.has_previous_page,
                        on_click=HistoryState.previous_page,
                        variant="soft",
                    ),
                    rx.text(HistoryState.page_label, color_scheme="gray", size="2"),
                    rx.button(
                        "Older",
                        disabled=~HistoryState.has_next_page,
                        on_click=HistoryState.next_page,
                        variant="soft",
                    ),
                    align="center",
                    justify="between",
                    width="100%",
                ),
            ),
            delete_dialog(),
            max_width=HISTORY_WIDTH,
            on_mount=HistoryState.load,
            padding="4",
            spacing="5",
            width="100%",
        ),
    )


def history_actions(download: rx.vars.ObjectVar[HistoryEntry]) -> rx.Component:
    """Create the buttons of the actions on a download of the history.

    Args:
        download: The download.

    Returns:
        The buttons that download the file, open the video, show the details
        of the download, and delete it.
    """
    return rx.flex(
        _action(
            "Download the file",
            "download",
            HistoryState.download_file(download.id),
            disabled=download.status != downloads.STATUS_COMPLETED,
        ),
        _action_link("Open the original URL", "external-link", download.url, is_external=True),
        _action_link(
            "Details of the download",
            "info",
            f"{state.INFO_ROUTE}/{download.id}",
            is_external=False,
        ),
        _action(
            "Delete the download",
            "trash-2",
            HistoryState.ask_delete(download.id),
            color_scheme="red",
        ),
        align="center",
        spacing="4",
    )


def history_page() -> rx.Component:
    """Create the page of the history: the login dialog, until the user is authenticated.

    Returns:
        The page.
    """
    return _page(history())


def history_row(download: rx.vars.ObjectVar[HistoryEntry]) -> rx.Component:
    """Create the row of a download of the history.

    Args:
        download: The download.

    Returns:
        The row: the title of the video downloads the file, once the download completed.
    """
    return rx.table.row(
        rx.table.cell(
            rx.checkbox(
                aria_label="Select the download",
                checked=download.is_selected,
                on_change=lambda checked: HistoryState.select(download.id, checked),
            ),
        ),
        rx.table.cell(download.id),
        rx.table.row_header_cell(
            rx.cond(
                download.status == downloads.STATUS_COMPLETED,
                rx.link(
                    download.short_title,
                    href="#",
                    on_click=HistoryState.download_file(download.id).prevent_default,
                    title="Download the file",
                ),
                download.short_title,
            ),
            min_width="14em",
            overflow_wrap="anywhere",
            # unlike the other cells of the row
            white_space="normal",
        ),
        rx.table.cell(
            rx.match(
                download.status,
                (
                    downloads.STATUS_COMPLETED,
                    rx.tooltip(
                        # a tooltip needs an element to describe
                        rx.el.span(status_badge(download.status)),
                        content=rx.cond(
                            download.retain,
                            "The file is kept forever",
                            f"The file is deleted {_local_time(download.expires_at)}",
                        ),
                    ),
                ),
                (downloads.STATUS_DOWNLOADING, progress(download)),
                (
                    downloads.STATUS_FAILED,
                    rx.tooltip(rx.el.span(status_badge(download.status)), content=download.error),
                ),
                status_badge(download.status),
            ),
        ),
        rx.table.cell(download.kind),
        rx.table.cell(
            # only what the download has: an audio has no codec to prefer,
            # and a format chosen after an analysis has neither a codec nor a quality
            rx.cond(download.codec != "", f"{download.codec} / ", ""),
            download.format,
            rx.cond(download.quality != "", f" / {download.quality}", ""),
        ),
        rx.table.cell(_value(download.size)),
        rx.table.cell(
            rx.checkbox(
                aria_label="Keep the file forever",
                checked=download.retain,
                disabled=~download.can_retain,
                on_change=lambda checked: HistoryState.set_retain(download.id, checked),
            ),
        ),
        rx.table.cell(history_actions(download)),
        rx.table.cell(download.speed),
        rx.table.cell(download.eta),
        align="center",
        key=download.id,
        white_space="nowrap",
    )


def home() -> rx.Component:
    """Create the view shown to an authenticated user: download a URL, or analyze it first.

    Returns:
        The view: the download form is shown after an analysis, until a download starts;
        then the confirmation of the download takes its place, until the user leaves the view.
    """
    return rx.center(
        rx.vstack(
            header(HISTORY_TITLE, state.HISTORY_ROUTE),
            request_form(),
            rx.cond(DownloadState.has_formats, download_form()),
            _callout(DownloadState.confirmation, "green", "circle_check", "status"),
            max_width=PAGE_WIDTH,
            on_mount=DownloadState.forget_confirmation,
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
    return _page(home())


def info() -> rx.Component:
    """Create the view of the details of a download.

    Returns:
        The view, which loads the download when it is shown.
    """
    return rx.center(
        rx.vstack(
            header("New download", state.HOME_ROUTE),
            rx.link(
                rx.flex(
                    _icon("arrow-left"),
                    HISTORY_TITLE,
                    align="center",
                    spacing="1",
                ),
                href=state.HISTORY_ROUTE,
            ),
            rx.foreach(InfoState.entries, info_card),
            rx.cond(
                InfoState.is_missing,
                rx.text(
                    "This download does not exist: it may have been deleted.",
                    color_scheme="gray",
                ),
            ),
            max_width=PAGE_WIDTH,
            on_mount=InfoState.load,
            padding="4",
            spacing="5",
            width="100%",
        ),
    )


def info_card(download: rx.vars.ObjectVar[HistoryEntry]) -> rx.Component:
    """Create the card of the details of a download.

    Args:
        download: The download.

    Returns:
        The card, with the buttons that download the file and delete the download.
    """
    is_completed = download.status == downloads.STATUS_COMPLETED
    is_failed = download.status == downloads.STATUS_FAILED
    is_running = download.status == downloads.STATUS_DOWNLOADING
    return rx.card(
        rx.vstack(
            rx.flex(
                rx.heading(download.title, as_="h2", overflow_wrap="anywhere", size="4"),
                rx.spacer(),
                status_badge(download.status),
                align="start",
                spacing="3",
                width="100%",
            ),
            rx.cond(
                is_failed,
                rx.text(download.error, color_scheme="red", role="alert", size="2"),
            ),
            rx.data_list.root(
                rx.cond(
                    is_running,
                    rx.fragment(
                        _info_item("Progress", progress(download)),
                        _info_item("Speed", _value(download.speed)),
                        _info_item("ETA", _value(download.eta)),
                    ),
                ),
                _info_item(
                    "Original URL", rx.link(download.url, href=download.url, is_external=True)
                ),
                _info_item("Type", download.kind),
                _info_item("Codec", _value(download.codec)),
                _info_item("Format", _value(download.format)),
                _info_item("Quality", _value(download.quality)),
                _info_item("File name", _value(download.file_name)),
                _info_item("File size", _value(download.size)),
                _info_item("Queued at", _local_time(download.created_at)),
                _info_item("Started at", _time(download.started_at)),
                _info_item(
                    rx.cond(is_failed, "Failed at", "Completed at"), _time(download.completed_at)
                ),
                _info_item(
                    "File kept",
                    rx.match(
                        download.status,
                        (downloads.STATUS_EXPIRED, "No: it was deleted"),
                        (downloads.STATUS_FAILED, MISSING),
                        rx.cond(
                            download.retain,
                            "Forever",
                            rx.cond(
                                is_completed,
                                f"Until {_local_time(download.expires_at)}",
                                "For 1 hour after the download",
                            ),
                        ),
                    ),
                ),
                size="2",
            ),
            rx.flex(
                rx.cond(
                    is_completed,
                    rx.button(
                        _icon("download"),
                        "Download",
                        on_click=HistoryState.download_file(download.id),
                    ),
                ),
                rx.alert_dialog.root(
                    rx.alert_dialog.trigger(
                        rx.button(
                            _icon("trash-2"),
                            "Delete",
                            color_scheme="red",
                            variant="soft",
                        ),
                    ),
                    rx.alert_dialog.content(
                        rx.alert_dialog.title("Delete the download?"),
                        rx.alert_dialog.description(
                            "The download is removed from the history, and its file is deleted. "
                            "If it is still running, it is stopped.",
                            size="2",
                        ),
                        rx.flex(
                            rx.alert_dialog.cancel(
                                rx.button("Cancel", color_scheme="gray", variant="soft"),
                            ),
                            rx.alert_dialog.action(
                                rx.button("Delete", color_scheme="red", on_click=InfoState.delete),
                            ),
                            justify="end",
                            margin_top="1em",
                            spacing="3",
                        ),
                    ),
                ),
                spacing="3",
            ),
            spacing="4",
            width="100%",
        ),
        width="100%",
    )


def info_page() -> rx.Component:
    """Create the page of a download: the login dialog, until the user is authenticated.

    Returns:
        The page.
    """
    return _page(info())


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


def progress(download: rx.vars.ObjectVar[HistoryEntry]) -> rx.Component:
    """Show how far a running download is.

    Args:
        download: The download.

    Returns:
        A bar and the percentage; or the badge of the status, while the percentage is unknown.
    """
    return rx.cond(
        download.progress_label != "",
        rx.flex(
            rx.progress(value=download.progress, width=PROGRESS_WIDTH),
            rx.text(download.progress_label, size="1"),
            align="center",
            spacing="2",
        ),
        status_badge(download.status),
    )


def request_form() -> rx.Component:
    """Create the form asking for the URL, and for how to download it.

    Returns:
        The form: "Download" starts a quick download, with the options of the form,
        and "Analyze" lists the formats of the URL, to choose one.
    """
    is_audio = DownloadState.quick_kind == ytdlp.KIND_AUDIO
    return rx.card(
        rx.form(
            rx.vstack(
                rx.flex(
                    rx.input(
                        aria_label="URL of the video",
                        auto_focus=True,
                        border_radius="var(--radius-3) 0 0 var(--radius-3)",
                        flex="1",
                        id=URL_INPUT_ID,
                        on_change=DownloadState.set_url,
                        placeholder="Enter the URL of a video",
                        required=True,
                        size="3",
                        type="url",
                        value=DownloadState.url,
                    ),
                    rx.button(
                        "Download",
                        border_radius="0",
                        disabled=DownloadState.is_analyzing,
                        size="3",
                        type="submit",
                    ),
                    rx.button(
                        "Analyze",
                        border_radius="0 var(--radius-3) var(--radius-3) 0",
                        loading=DownloadState.is_analyzing,
                        on_click=DownloadState.analyze,
                        size="3",
                        type="button",
                        variant="outline",
                    ),
                    width="100%",
                ),
                rx.grid(
                    _option(
                        "Type",
                        KIND_SELECT_ID,
                        DownloadState.quick_kind,
                        DownloadState.set_quick_kind,
                        KIND_LABELS,
                    ),
                    rx.cond(
                        is_audio,
                        _option(
                            "Codec",
                            CODEC_SELECT_ID,
                            ytdlp.DEFAULT_CODEC,
                            DownloadState.set_quick_video_codec,
                            AUDIO_CODEC_LABELS,
                        ),
                        _option(
                            "Codec",
                            CODEC_SELECT_ID,
                            DownloadState.quick_video_codec,
                            DownloadState.set_quick_video_codec,
                            VIDEO_CODEC_LABELS,
                        ),
                    ),
                    rx.cond(
                        is_audio,
                        _option(
                            "Format",
                            FORMAT_SELECT_ID,
                            DownloadState.quick_audio_format,
                            DownloadState.set_quick_audio_format,
                            AUDIO_FORMAT_LABELS,
                        ),
                        _option(
                            "Format",
                            FORMAT_SELECT_ID,
                            DownloadState.quick_video_format,
                            DownloadState.set_quick_video_format,
                            VIDEO_FORMAT_LABELS,
                        ),
                    ),
                    rx.cond(
                        is_audio,
                        _option(
                            "Quality",
                            QUALITY_SELECT_ID,
                            DownloadState.quick_audio_quality,
                            DownloadState.set_quick_audio_quality,
                            AUDIO_QUALITY_LABELS,
                        ),
                        _option(
                            "Quality",
                            QUALITY_SELECT_ID,
                            DownloadState.quick_video_quality,
                            DownloadState.set_quick_video_quality,
                            VIDEO_QUALITY_LABELS,
                        ),
                    ),
                    columns=rx.breakpoints(initial="1", xs="2", md="4"),
                    spacing="3",
                    width="100%",
                ),
                _field(
                    "File Name",
                    FILE_NAME_INPUT_ID,
                    rx.input(
                        id=FILE_NAME_INPUT_ID,
                        max_length=ytdlp.FILE_NAME_MAX_LENGTH,
                        on_change=DownloadState.set_file_name,
                        placeholder="Leave blank to use the title of the video",
                        value=DownloadState.file_name,
                        width="100%",
                    ),
                ),
                rx.checkbox(
                    "Keep the file forever",
                    checked=DownloadState.retain,
                    on_change=DownloadState.set_retain,
                ),
                _callout(DownloadState.request_error, "red", "triangle_alert", "alert"),
                spacing="4",
            ),
            on_submit=DownloadState.quick_download,
        ),
        size="3",
        width="100%",
    )


def status_badge(status: rx.Var[str]) -> rx.Component:
    """Create the badge that tells the status of a download.

    Args:
        status: The status of the download.

    Returns:
        The badge.
    """
    return rx.match(
        status,
        (downloads.STATUS_COMPLETED, rx.badge("Completed", color_scheme="green")),
        (
            downloads.STATUS_DOWNLOADING,
            rx.badge(rx.spinner(size="1"), "Downloading", color_scheme="blue"),
        ),
        (downloads.STATUS_FAILED, rx.badge("Failed", color_scheme="red")),
        (downloads.STATUS_QUEUED, rx.badge("Queued", color_scheme="gray")),
        rx.badge("Expired", color_scheme="gray", variant="outline"),
    )
