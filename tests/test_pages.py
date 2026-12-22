"""Tests for the pages of the Web application.

:copyright: Copyright (C) 2026 Alberto Pettarin
:license: GNU General Public License v3.0 (see the LICENSE file for details)
"""

import reflex as rx

from yudo import api, downloads, pages, state, ytdlp
from yudo.app import app
from yudo.state import DownloadState, HistoryState


def _submit_handler(card: rx.Component) -> str:
    """Describe the event handler of the form in a card."""
    (form,) = card.children
    return str(form.event_triggers["on_submit"])


def test_app_keeps_the_downloads_tidy():
    assert downloads.run_housekeeping in app.get_lifespan_tasks()


def test_app_serves_the_api_beneath_the_web_application():
    assert app.api_transformer is api.api


def test_app_serves_the_history_page():
    assert app.router(state.HISTORY_ROUTE) == "history"


def test_app_serves_the_index_page():
    assert isinstance(app, rx.App)
    assert app.router("/") == "index"


def test_download_form_asks_for_the_format_only():
    rendered = str(pages.download_form())
    assert "download_state.analyzed_title" in rendered
    assert 'name:"format"' in rendered
    # the name of the file and its retention are asked by the request form
    assert "file_name" not in rendered
    assert "Checkbox" not in rendered
    assert rendered.count('type:"submit"') == 1
    assert "Download selected format" in rendered
    assert "download_state.download_error" in rendered
    # the confirmation is not in the form, which is hidden when a download starts
    assert "download_state.confirmation" not in rendered
    assert "DownloadState.download" in _submit_handler(pages.download_form())


def test_download_form_shows_the_two_panels_in_one_group_of_formats():
    rendered = str(pages.download_form())
    # one group: a format of a panel cannot be chosen together with one of the other panel
    assert rendered.count("RadioGroup.Root") == 1
    assert rendered.count("RadioGroup.Item") == 2
    assert rendered.index('"Video"') < rendered.index('"Audio only"')
    assert rendered.index("download_state.video_formats") < rendered.index(
        "download_state.audio_formats"
    )
    assert "No video format is available." in rendered
    assert "No audio-only format is available." in rendered


def test_formats_panel_lists_the_formats_or_tells_that_there_are_none():
    rendered = str(pages.formats_panel("Title", DownloadState.audio_formats, "Nothing here."))
    assert '"Title"' in rendered
    assert "isTrue(" in rendered
    assert "download_state.audio_formats" in rendered
    assert "RadioGroup.Item" in rendered
    assert '?.["id"]' in rendered
    assert '?.["label"]' in rendered
    assert "ScrollArea" in rendered
    assert '"Nothing here."' in rendered


def test_header_shows_the_button_that_opens_the_other_view():
    rendered = str(pages.header("Other view", "/other"))
    assert "Other view" in rendered
    assert "_redirect" in rendered
    assert '"/other"' in rendered
    assert rendered.index("Other view") < rendered.index("Sign out")


def test_header_shows_the_user_and_the_sign_out_button():
    rendered = str(pages.header("Other view", "/other"))
    assert "auth_state.username" in rendered
    assert "auth_state.logout" in rendered
    assert "Sign out" in rendered


def test_history_item_shows_the_details_of_the_download():
    rendered = str(pages.history_item(HistoryState.entries[0]))
    for field in ("created_at", "error", "expires_at", "file_name", "kind", "retain", "status"):
        assert f'["{field}"]' in rendered
    assert rendered.count("toLocaleString()") == 2
    assert "Audio only" in rendered
    assert "Video" in rendered
    assert "Requested" in rendered
    assert "The file is retained" in rendered
    assert "The file is deleted" in rendered
    assert "The file was deleted" in rendered
    assert "Completed" in rendered


def test_history_item_shows_the_button_that_downloads_the_file():
    rendered = str(pages.history_item(HistoryState.entries[0]))
    assert '"Download"' in rendered
    assert "history_state.download_file" in rendered
    assert '["download_id"] : ' in rendered
    assert '["id"]' in rendered
    completed = rendered.index('JSON.stringify("completed")')
    expired = rendered.index('JSON.stringify("expired")')
    assert completed < rendered.index("history_state.download_file") < expired


def test_history_item_shows_the_options_of_a_quick_download():
    rendered = str(pages.history_item(HistoryState.entries[0]))
    # a quick download has no format chosen after an analysis
    assert '?.["format_id"]?.valueOf?.() === ""' in rendered
    for field in ("codec", "format", "quality"):
        assert f'["{field}"]' in rendered
    for labels in (
        pages.AUDIO_FORMAT_LABELS,
        pages.AUDIO_QUALITY_LABELS,
        pages.VIDEO_CODEC_LABELS,
        pages.VIDEO_FORMAT_LABELS,
        pages.VIDEO_QUALITY_LABELS,
    ):
        for option, label in labels.items():
            assert f'case JSON.stringify("{option}"):  return ("{label}")' in rendered


def test_history_item_shows_the_title_or_the_url_as_a_link_to_the_video():
    rendered = str(pages.history_item(HistoryState.entries[0]))
    assert '["title"]' in rendered
    assert rendered.count('["url"]') == 2
    assert "_blank" in rendered


def test_history_loads_the_downloads_when_it_is_shown():
    view = pages.history()
    (stack,) = view.children
    assert "HistoryState.load" in str(stack.event_triggers["on_mount"])
    rendered = str(view)
    assert "history_state.entries" in rendered
    assert "history_state.has_entries" in rendered
    assert "No downloads yet." in rendered


def test_history_page_shows_the_dialog_or_the_history():
    rendered = str(pages.history_page())
    assert "is_hydrated" in rendered
    assert "auth_state.is_authenticated" in rendered
    assert "Sign in" in rendered
    assert "history_state.entries" in rendered


def test_history_shows_the_buttons_that_change_the_page():
    rendered = str(pages.history())
    assert "history_state.has_previous_page" in rendered
    assert "history_state.has_next_page" in rendered
    assert "history_state.page_label" in rendered
    assert "history_state.previous_page" in rendered
    assert "history_state.next_page" in rendered
    assert "Newer" in rendered
    assert "Older" in rendered


def test_history_shows_the_user_and_the_buttons_of_the_header():
    rendered = str(pages.history())
    assert "auth_state.username" in rendered
    assert "New download" in rendered
    assert f'["path"] : "{state.HOME_ROUTE}"' in rendered
    assert "Sign out" in rendered


def test_home_shows_the_button_that_opens_the_history():
    rendered = str(pages.home())
    assert "History" in rendered
    assert f'["path"] : "{state.HISTORY_ROUTE}"' in rendered


def test_home_shows_the_confirmation_of_a_download_below_the_forms():
    rendered = str(pages.home())
    assert 'role:"status"' in rendered
    assert rendered.index("download_state.has_formats") < rendered.index(
        "download_state.confirmation"
    )


def test_home_shows_the_download_form_after_an_analysis():
    rendered = str(pages.home())
    assert "Analyze" in rendered
    assert "download_state.has_formats" in rendered
    assert "Download" in rendered


def test_home_shows_the_user_and_the_sign_out_button():
    rendered = str(pages.home())
    assert "auth_state.username" in rendered
    assert "auth_state.logout" in rendered
    assert "Sign out" in rendered


def test_index_shows_the_dialog_or_the_home_view():
    rendered = str(pages.index())
    assert "is_hydrated" in rendered
    assert "auth_state.is_authenticated" in rendered
    assert "Sign in" in rendered
    assert "Sign out" in rendered


def test_login_dialog_asks_for_the_username_and_the_password():
    rendered = str(pages.login_dialog())
    assert 'name:"username"' in rendered
    assert 'name:"password"' in rendered
    assert 'type:"password"' in rendered
    assert "onSubmit" in rendered
    assert "auth_state.error" in rendered


def test_request_form_asks_for_the_file_name_and_the_retention():
    rendered = str(pages.request_form())
    assert f'id:"{pages.FILE_NAME_INPUT_ID}"' in rendered
    assert '"File Name"' in rendered
    assert "download_state.file_name" in rendered
    assert "download_state.set_file_name" in rendered
    assert f"maxLength:{ytdlp.FILE_NAME_MAX_LENGTH}" in rendered
    assert rendered.count("Checkbox") == 1
    assert "checked:reflex___state____state__yudo___state____auth_state__yudo___state____" in (
        rendered
    )
    assert "download_state.retain" in rendered
    assert "download_state.set_retain" in rendered
    assert '"Keep the file forever"' in rendered


def test_request_form_asks_for_the_url_to_download_or_to_analyze():
    rendered = str(pages.request_form())
    assert f'id:"{pages.URL_INPUT_ID}"' in rendered
    assert 'type:"url"' in rendered
    assert "download_state.url" in rendered
    assert "download_state.set_url" in rendered
    assert "download_state.request_error" in rendered
    # "Download" submits the form, so the Enter key starts a quick download too
    assert rendered.count('type:"submit"') == 1
    assert rendered.index('"Download"') < rendered.index('"Analyze"')
    assert "DownloadState.quick_download" in _submit_handler(pages.request_form())
    # "Analyze" does not submit the form
    assert rendered.count('type:"button"') == 1
    assert rendered.index("download_state.analyze") < rendered.index('"Analyze"')
    assert "download_state.is_analyzing" in rendered
    assert "Subscribe" not in rendered


def test_request_form_offers_the_options_of_the_quick_downloads():
    rendered = str(pages.request_form())
    for label, select_id in (
        ("Type", pages.KIND_SELECT_ID),
        ("Codec", pages.CODEC_SELECT_ID),
        ("Format", pages.FORMAT_SELECT_ID),
        ("Quality", pages.QUALITY_SELECT_ID),
    ):
        assert f'htmlFor:"{select_id}"' in rendered
        assert f'"{label}"' in rendered
        assert f'id:"{select_id}"' in rendered
    for name in (
        "quick_audio_format",
        "quick_audio_quality",
        "quick_kind",
        "quick_video_codec",
        "quick_video_format",
        "quick_video_quality",
    ):
        assert f"download_state.{name}_rx_state_" in rendered
        assert f"download_state.set_{name}" in rendered
    for labels in (
        pages.AUDIO_FORMAT_LABELS,
        pages.AUDIO_QUALITY_LABELS,
        pages.KIND_LABELS,
        pages.VIDEO_CODEC_LABELS,
        pages.VIDEO_FORMAT_LABELS,
        pages.VIDEO_QUALITY_LABELS,
    ):
        for option, label in labels.items():
            assert f'RadixThemesSelect.Item,{{value:"{option}"}},"{label}"' in rendered
    # the options of the three selects depend on the type
    assert rendered.count("download_state.quick_kind_rx_state_?.valueOf?.() ===") == 3
    # an audio has no codec to prefer: its only option cannot be changed
    assert rendered.count("disabled:true") == 1


def test_request_form_offers_the_options_that_yt_dlp_knows_in_the_same_order():
    assert list(pages.AUDIO_CODEC_LABELS) == [ytdlp.DEFAULT_CODEC]
    assert list(pages.AUDIO_FORMAT_LABELS) == list(ytdlp.AUDIO_FORMATS)
    assert list(pages.AUDIO_QUALITY_LABELS) == list(ytdlp.AUDIO_QUALITIES)
    assert set(pages.KIND_LABELS) == ytdlp.KINDS
    assert list(pages.VIDEO_CODEC_LABELS) == list(ytdlp.VIDEO_CODECS)
    assert list(pages.VIDEO_FORMAT_LABELS) == list(ytdlp.VIDEO_FORMATS)
    assert list(pages.VIDEO_QUALITY_LABELS) == list(ytdlp.VIDEO_QUALITIES)


def test_status_badge_tells_every_status():
    rendered = str(pages.status_badge(HistoryState.entries[0].status))
    for status in (
        downloads.STATUS_COMPLETED,
        downloads.STATUS_DOWNLOADING,
        downloads.STATUS_FAILED,
        downloads.STATUS_QUEUED,
    ):
        assert f'JSON.stringify("{status}")' in rendered
        assert f'"{status.capitalize()}"' in rendered
    assert '"Expired"' in rendered
