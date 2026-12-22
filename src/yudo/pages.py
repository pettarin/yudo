"""Pages and components of the yudo Web application.

:copyright: Copyright (C) 2026 Alberto Pettarin
:license: GNU General Public License v3.0 (see the LICENSE file for details)
"""

from typing import Literal

import reflex as rx

from yudo import downloads, state, ytdlp
from yudo.state import AuthState, DownloadState, HistoryState

APP_NAME = "yudo"
AUDIO_FORMAT_LABELS = {"auto": "Auto", "m4a": "M4A", "mp3": "MP3", "ogg": "OGG"}
AUDIO_QUALITY_LABELS = {
    "best": "Best",
    "192k": "192 kbps",
    "128k": "128 kbps",
    "96k": "96 kbps",
}
# an audio has no codec to prefer
AUDIO_CODEC_LABELS = {"auto": "Auto"}
CODEC_SELECT_ID = "codec"
DIALOG_WIDTH = "22em"
FILE_NAME_INPUT_ID = "file-name"
FORMATS_MAX_HEIGHT = "22em"
FORMATS_SCROLLBAR_GUTTER = "1em"
FORMAT_SELECT_ID = "format"
HISTORY_TITLE = "History"
KIND_LABELS = {"video": "Video", "audio": "Audio only"}
KIND_SELECT_ID = "kind"
PAGE_WIDTH = "46em"
PASSWORD_INPUT_ID = "password"
QUALITY_SELECT_ID = "quality"
URL_INPUT_ID = "url"
USERNAME_INPUT_ID = "username"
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


def _label(value: rx.Var[str], labels: dict[str, str]) -> rx.Var[str]:
    """Show the label of an option of a quick download.

    Args:
        value: The option.
        labels: The labels of the options.

    Returns:
        The label of the option, or the option itself if it has no label.
    """
    return rx.match(value, *labels.items(), value)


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


def _quick_options(download: rx.vars.ObjectVar[downloads.Download]) -> rx.Component:
    """Describe the options of a quick download of the history.

    Args:
        download: The quick download.

    Returns:
        The options that the download was asked with.
    """
    return rx.cond(
        download.kind == ytdlp.KIND_AUDIO,
        rx.fragment(
            " · Format: ",
            _label(download.format, AUDIO_FORMAT_LABELS),
            " · Quality: ",
            _label(download.quality, AUDIO_QUALITY_LABELS),
        ),
        rx.fragment(
            " · Codec: ",
            _label(download.codec, VIDEO_CODEC_LABELS),
            " · Format: ",
            _label(download.format, VIDEO_FORMAT_LABELS),
            " · Quality: ",
            _label(download.quality, VIDEO_QUALITY_LABELS),
        ),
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
                rx.text(
                    "Choose one format: each panel lists the best quality first",
                    color_scheme="gray",
                    size="2",
                ),
                # one group for both the panels, so that only one format can be chosen
                rx.radio_group.root(
                    rx.grid(
                        formats_panel(
                            "Video",
                            DownloadState.video_formats,
                            "No video format is available.",
                        ),
                        formats_panel(
                            "Audio only",
                            DownloadState.audio_formats,
                            "No audio-only format is available.",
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
                        rx.foreach(
                            formats, lambda fmt: rx.radio_group.item(fmt.label, value=fmt.id)
                        ),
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
            rx.heading(HISTORY_TITLE, as_="h2", size="5"),
            rx.cond(
                HistoryState.has_entries,
                rx.vstack(
                    rx.foreach(HistoryState.entries, history_item),
                    spacing="3",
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
            max_width=PAGE_WIDTH,
            on_mount=HistoryState.load,
            padding="4",
            spacing="5",
            width="100%",
        ),
    )


def history_item(download: rx.vars.ObjectVar[downloads.Download]) -> rx.Component:
    """Create the card of a download of the history.

    Args:
        download: The download.

    Returns:
        The card, with the video, the status of the download, and its details.
    """
    return rx.card(
        rx.vstack(
            rx.flex(
                rx.link(
                    rx.cond(download.title != "", download.title, download.url),
                    href=download.url,
                    is_external=True,
                    overflow_wrap="anywhere",
                    weight="medium",
                ),
                rx.spacer(),
                status_badge(download.status),
                align="start",
                spacing="3",
                width="100%",
            ),
            rx.text(
                rx.cond(download.kind == ytdlp.KIND_AUDIO, "Audio only", "Video"),
                rx.cond(download.format_id == "", _quick_options(download)),
                rx.cond(download.file_name != "", rx.fragment(" · ", download.file_name)),
                " · Requested ",
                _local_time(download.created_at),
                color_scheme="gray",
                overflow_wrap="anywhere",
                size="2",
            ),
            rx.match(
                download.status,
                (
                    downloads.STATUS_COMPLETED,
                    rx.flex(
                        rx.text(
                            rx.cond(
                                download.retain,
                                "The file is retained",
                                rx.fragment(
                                    "The file is deleted ", _local_time(download.expires_at)
                                ),
                            ),
                            size="2",
                        ),
                        rx.spacer(),
                        rx.button(
                            "Download",
                            on_click=HistoryState.download_file(download.id),
                            size="1",
                            variant="soft",
                        ),
                        align="center",
                        spacing="3",
                        width="100%",
                    ),
                ),
                (
                    downloads.STATUS_EXPIRED,
                    rx.text("The file was deleted", color_scheme="gray", size="2"),
                ),
                (
                    downloads.STATUS_FAILED,
                    rx.text(download.error, color_scheme="red", role="alert", size="2"),
                ),
                rx.fragment(),
            ),
            spacing="2",
            width="100%",
        ),
        width="100%",
    )


def history_page() -> rx.Component:
    """Create the page of the history: the login dialog, until the user is authenticated.

    Returns:
        The page.
    """
    return _page(history())


def home() -> rx.Component:
    """Create the view shown to an authenticated user: download a URL, or analyze it first.

    Returns:
        The view: the download form is shown after an analysis, until a download starts;
        then the confirmation of the download takes its place.
    """
    return rx.center(
        rx.vstack(
            header(HISTORY_TITLE, state.HISTORY_ROUTE),
            request_form(),
            rx.cond(DownloadState.has_formats, download_form()),
            _callout(DownloadState.confirmation, "green", "circle_check", "status"),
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
    return _page(home())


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
                    "File name (optional)",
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
                    "Retain the file (otherwise it is deleted 1 hour after the download)",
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
