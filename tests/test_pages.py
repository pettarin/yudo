"""Tests for the pages of the Web application.

:copyright: Copyright (C) 2026 Alberto Pettarin
:license: GNU General Public License v3.0 (see the LICENSE file for details)
"""

import json
import re

import reflex as rx

from yudo import api, downloads, pages, state, ytdlp
from yudo.app import app
from yudo.state import DownloadState, HistoryState, InfoState

# how a link that opens in another tab of the browser, or in the same one, is rendered
BLANK_TARGET = 'target:(true ? "_blank" : "")'
SAME_TARGET = 'target:(false ? "_blank" : "")'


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


def test_app_serves_the_info_page_of_every_download():
    assert app.router(f"{state.INFO_ROUTE}/42") == "downloads/[download_id]"


def test_app_serves_the_index_page():
    assert isinstance(app, rx.App)
    assert app.router("/") == "index"


def test_delete_dialog_asks_to_confirm_the_deletion():
    rendered = str(pages.delete_dialog())
    assert (
        "open:reflex___state____state__yudo___state____auth_state__yudo___state____history_state.is_deleting"
        in rendered
    )
    assert "history_state.delete_title" in rendered
    assert "Delete the download?" in rendered
    # the Escape key cancels, like the button
    assert rendered.count("history_state.cancel_delete") == 2
    assert rendered.count("history_state.confirm_delete") == 1
    assert rendered.index('"Cancel"') < rendered.index('"Delete"')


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


def test_download_form_has_no_hint_above_the_panels():
    rendered = str(pages.download_form())
    assert "Choose one format" not in rendered
    assert "best quality first" not in rendered
    # the title of the video is followed by the panels
    assert rendered.index("download_state.analyzed_title") < rendered.index("RadioGroup.Root")


def test_download_form_shows_the_two_panels_in_one_group_of_formats():
    rendered = str(pages.download_form())
    # one group: a format of a panel cannot be chosen together with one of the other panel
    assert rendered.count("RadioGroup.Root") == 1
    assert rendered.count("RadioGroup.Item") == 2
    assert rendered.index('"Video"') < rendered.index('"Audio"')
    assert rendered.index("download_state.video_formats") < rendered.index(
        "download_state.audio_formats"
    )
    assert "No video format is available." in rendered
    assert "No audio format is available." in rendered


def test_format_option_describes_the_format_in_two_rows():
    rendered = str(pages.format_option(DownloadState.video_formats[0]))
    assert rendered.count("RadioGroup.Item") == 1
    assert "value:" in rendered
    # the first row: the identifier, in brackets, and what tells the quality
    opening, identifier, closing = (
        rendered.index(part) for part in ('"["', '?.["id"],"] "', '"] "')
    )
    summary = rendered.index('?.["summary"]')
    details = rendered.index('?.["details"]')
    assert opening < identifier <= closing < summary < details
    # the second row is another block, with the details of the file
    assert rendered.count('["display"] : "block"') == 2
    assert '?.["label"]' not in rendered


def test_formats_panel_lists_the_formats_or_tells_that_there_are_none():
    rendered = str(pages.formats_panel("Title", DownloadState.audio_formats, "Nothing here."))
    assert '"Title"' in rendered
    assert "isTrue(" in rendered
    assert "download_state.audio_formats" in rendered
    assert "RadioGroup.Item" in rendered
    assert '?.["id"]' in rendered
    assert '?.["summary"]' in rendered
    assert '?.["details"]' in rendered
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


def test_history_actions_shows_the_buttons_that_download_and_delete():
    rendered = str(pages.history_actions(HistoryState.entries[0]))
    assert "history_state.download_file" in rendered
    assert "history_state.ask_delete" in rendered
    assert rendered.count('["download_id"] : ') == 2
    # only a completed download has a file, and every download can be deleted
    assert re.search(r'disabled:!\(\(.*?\["status"\].*? === "completed"', rendered)
    assert rendered.count("disabled:") == 2
    assert "disabled:false" in rendered
    assert rendered.index("disabled:!") < rendered.index("disabled:false")


def test_history_actions_shows_the_links_to_the_video_and_to_the_details():
    rendered = str(pages.history_actions(HistoryState.entries[0]))
    # the video opens in another tab, the details in the same one
    assert rendered.count(BLANK_TARGET) == 1
    assert rendered.count(SAME_TARGET) == 1
    assert BLANK_TARGET + ",to:" in rendered
    assert '?.["url"]}' in rendered
    assert f'{SAME_TARGET},to:("{state.INFO_ROUTE}/"+' in rendered
    assert '["id"]' in rendered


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


def test_history_row_shows_the_checkbox_that_retains_the_file():
    rendered = str(pages.history_row(HistoryState.entries[0]))
    label = rendered.index('"aria-label":"Keep the file forever"')
    # up to the cell of the actions
    checkbox = rendered[label : rendered.index("RadixThemesTable.Cell", label)]
    assert '?.["retain"]' in checkbox
    # not for a download that has no file anymore
    assert "disabled:!(" in checkbox
    assert '?.["can_retain"]' in checkbox
    assert "history_state.set_retain" in checkbox
    assert '["download_id"] : ' in checkbox
    assert '["retain"] : _ev_0' in checkbox
    # after the size of the file, and before the actions
    assert rendered.index('?.["size"]') < label < rendered.index('"aria-label":"Download the file"')


def test_history_row_shows_the_checkbox_that_selects_the_download():
    rendered = str(pages.history_row(HistoryState.entries[0]))
    # the other checkbox retains the file
    assert rendered.count("RadixThemesCheckbox") == 2
    assert '"aria-label":"Select the download"' in rendered
    assert "checked:" in rendered
    assert '?.["is_selected"]' in rendered
    handler = rendered.index("history_state.select")
    assert '["download_id"] : ' in rendered[handler : handler + 300]
    assert '["checked"] : _ev_0' in rendered[handler : handler + 300]
    # before the identifier and the title of the video
    assert rendered.index("RadixThemesCheckbox") < rendered.index("RadixThemesTable.RowHeaderCell")


def test_history_row_shows_the_codec_the_format_and_the_quality_in_one_cell():
    rendered = str(pages.history_row(HistoryState.entries[0]))
    (cell,) = re.findall(
        r'jsx\(RadixThemesTable\.Cell,\{\},[^j]*\["codec"\].*?\["quality"\]\) : ""\)\)', rendered
    )
    codec, format_, quality = (
        cell.index(f'?.["{field}"]') for field in ("codec", "format", "quality")
    )
    assert codec < format_ < quality
    # the codec and the quality are shown, with their separators, only if the download has them
    assert cell.count('=== ""') == 2
    assert '?.["codec"]+" / ") : ""' in cell
    assert '(" / "+' in cell
    assert cell.count('?.["format"]') == 1
    # what is missing leaves no dash
    assert json.dumps(pages.MISSING) not in cell


def test_history_row_shows_the_download():
    rendered = str(pages.history_row(HistoryState.entries[0]))
    for field in (
        "can_retain",
        "codec",
        "error",
        "eta",
        "expires_at",
        "format",
        "id",
        "kind",
        "progress",
        "progress_label",
        "quality",
        "retain",
        "short_title",
        "size",
        "speed",
        "status",
        "url",
    ):
        assert f'["{field}"]' in rendered
    # when the download was requested is among its details, not in its row
    assert '["created_at"]' not in rendered
    assert rendered.count("toLocaleString()") == 1
    # the identifier of the download comes first
    assert rendered.index("RadixThemesTable.Cell,{},") < rendered.index(
        "RadixThemesTable.RowHeaderCell"
    )
    assert rendered.index('?.["id"])') < rendered.index("RadixThemesTable.RowHeaderCell")
    assert "The file is kept forever" in rendered
    assert "The file is deleted " in rendered
    assert "RadixThemesProgress" in rendered
    assert json.dumps(pages.MISSING) in rendered
    # the rows are told apart by their downloads, while they move
    assert "key:" in rendered


def test_history_row_shows_the_speed_and_the_time_left_at_the_end():
    rendered = str(pages.history_row(HistoryState.entries[0]))
    last_action = rendered.index('"aria-label":"Delete the download"')
    assert last_action < rendered.index('?.["speed"]') < rendered.index('?.["eta"]')
    assert rendered.rindex("RadixThemesTable.Cell") == rendered.rindex(
        "RadixThemesTable.Cell", 0, rendered.index('?.["eta"]')
    )


def test_history_row_shows_the_title_that_downloads_the_file_once_completed():
    rendered = str(pages.history_row(HistoryState.entries[0]))
    # the title is cut, with or without the link
    assert rendered.count('["short_title"]') == 2
    assert '["title"]' not in rendered
    link = rendered.index('to:"#"')
    assert rendered.index('"completed"') < link
    handler = rendered.index("history_state.download_file")
    assert handler < link
    assert '["preventDefault"] : true' in rendered[handler:link]
    # the title does not open the video: only its action does
    assert rendered.count(BLANK_TARGET) == 1
    assert link < rendered.index(BLANK_TARGET)


def test_history_shows_the_button_that_deletes_the_selected_downloads():
    rendered = str(pages.history())
    assert '"Delete Selected"' in rendered
    button = rendered.index("history_state.delete_selected")
    # at the top: above the table
    assert (
        rendered.index(f'"{pages.HISTORY_TITLE}"')
        < button
        < rendered.index("RadixThemesTable.Root")
    )
    assert "disabled:!(" in rendered[button - 400 : button]
    assert "history_state.has_selection" in rendered[button - 400 : button]
    # it does not ask to confirm
    assert rendered.count("history_state.delete_selected") == 1
    assert "confirm" not in rendered[button : button + 200]


def test_history_shows_the_button_that_downloads_the_selected_files():
    rendered = str(pages.history())
    assert '"Download Selected"' in rendered
    assert rendered.count("history_state.download_selected") == 1
    button = rendered.index("history_state.download_selected")
    assert "disabled:!(" in rendered[button - 400 : button]
    assert "history_state.has_selected_files" in rendered[button - 400 : button]
    # at the top, to the left of the button that deletes
    title = rendered.index(f'"{pages.HISTORY_TITLE}"')
    assert title < button < rendered.index("history_state.delete_selected")
    assert title < rendered.index('"Download Selected"') < rendered.index('"Delete Selected"')
    assert rendered.index('"Delete Selected"') < rendered.index("RadixThemesTable.Root")


def test_history_shows_the_buttons_that_change_the_page():
    rendered = str(pages.history())
    assert "history_state.has_previous_page" in rendered
    assert "history_state.has_next_page" in rendered
    assert "history_state.page_label" in rendered
    assert "history_state.previous_page" in rendered
    assert "history_state.next_page" in rendered
    assert "Newer" in rendered
    assert "Older" in rendered


def test_history_shows_the_buttons_that_select_the_downloads_by_status():
    rendered = str(pages.history())
    labels = ('"Select Failed"', '"Select Completed"', '"Download Selected"', '"Delete Selected"')
    positions = [rendered.index(label) for label in labels]
    # at the top, from the left to the right
    assert positions == sorted(positions)
    assert rendered.index(f'"{pages.HISTORY_TITLE}"') < positions[0]
    assert positions[-1] < rendered.index("RadixThemesTable.Root")
    assert rendered.count("history_state.select_status") == 2
    failed = rendered.index('"Select Failed"')
    completed = rendered.index('"Select Completed"')
    download = rendered.index('"Download Selected"')
    for start, end, status, flag in (
        (rendered.rindex("jsx(RadixThemesButton", 0, failed), failed, "failed", "has_failed"),
        (
            rendered.rindex("jsx(RadixThemesButton", 0, completed),
            completed,
            "completed",
            "has_completed",
        ),
    ):
        button = rendered[start:end]
        assert "history_state.select_status" in button
        assert f'["status"] : "{status}"' in button
        # nothing to select
        assert "disabled:!(" in button
        assert f"history_state.{flag}" in button
    assert completed < download


def test_history_shows_the_checkbox_that_selects_all_the_downloads_of_the_page():
    rendered = str(pages.history())
    assert '"aria-label":"Select all the downloads of the page"' in rendered
    assert "history_state.is_all_selected" in rendered
    assert rendered.count("history_state.select_all") == 1
    handler = rendered.index("history_state.select_all")
    assert '["checked"] : _ev_0' in rendered[handler : handler + 200]


def test_history_shows_the_table_of_the_downloads_and_the_dialog():
    rendered = str(pages.history())
    assert "RadixThemesTable.Root" in rendered
    headers = (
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
    positions = [rendered.index(f'"{header}"') for header in headers]
    assert positions == sorted(positions)
    # the first column selects the downloads
    assert rendered.count("RadixThemesTable.ColumnHeaderCell") == len(headers) + 1
    assert rendered.index("RadixThemesTable.ColumnHeaderCell") < rendered.index(
        "history_state.select_all"
    )
    assert rendered.index("history_state.select_all") < rendered.index('"ID"')
    assert '"Requested"' not in rendered
    # the quality is in the column of the codec and of the format
    assert '"Quality"' not in rendered
    assert '"Codec / Format"' not in rendered
    assert "RadixThemesAlertDialog.Root" in rendered
    assert "history_state.is_deleting" in rendered


def test_history_shows_the_user_and_the_buttons_of_the_header():
    rendered = str(pages.history())
    assert "auth_state.username" in rendered
    assert "New download" in rendered
    assert f'["path"] : "{state.HOME_ROUTE}"' in rendered
    assert "Sign out" in rendered


def test_home_forgets_the_confirmation_of_a_download_when_it_is_shown_again():
    (stack,) = pages.home().children
    assert "DownloadState.forget_confirmation" in str(stack.event_triggers["on_mount"])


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


def test_info_card_shows_the_buttons_that_download_and_delete():
    rendered = str(pages.info_card(InfoState.entries[0]))
    assert "history_state.download_file" in rendered
    assert '["download_id"] : ' in rendered
    assert '"Download"' in rendered
    assert "RadixThemesAlertDialog.Trigger" in rendered
    assert "Delete the download?" in rendered
    assert rendered.count("info_state.delete") == 1
    assert rendered.index('"Cancel"') < rendered.index("info_state.delete")


def test_info_card_shows_the_details_of_the_download():
    rendered = str(pages.info_card(InfoState.entries[0]))
    for label in (
        "Progress",
        "Speed",
        "ETA",
        "Original URL",
        "Type",
        "Codec",
        "Format",
        "Quality",
        "File name",
        "File size",
        "Queued at",
        "Started at",
        "Completed at",
        "Failed at",
        "File kept",
    ):
        assert f'"{label}"' in rendered
    for field in (
        "codec",
        "completed_at",
        "created_at",
        "error",
        "eta",
        "expires_at",
        "file_name",
        "format",
        "id",
        "kind",
        "progress",
        "progress_label",
        "quality",
        "retain",
        "size",
        "speed",
        "started_at",
        "status",
        "title",
        "url",
    ):
        assert f'["{field}"]' in rendered
    assert rendered.count("toLocaleString()") == 4
    assert rendered.count(BLANK_TARGET) == 1
    for retention in ("Forever", "Until ", "For 1 hour after the download", "No: it was deleted"):
        assert retention in rendered
    assert 'role:"alert"' in rendered


def test_info_loads_the_download_when_it_is_shown():
    view = pages.info()
    (stack,) = view.children
    assert "InfoState.load" in str(stack.event_triggers["on_mount"])
    rendered = str(view)
    assert "info_state.entries" in rendered
    assert "info_state.is_missing" in rendered
    assert "This download does not exist" in rendered


def test_info_page_shows_the_dialog_or_the_download():
    rendered = str(pages.info_page())
    assert "is_hydrated" in rendered
    assert "auth_state.is_authenticated" in rendered
    assert "Sign in" in rendered
    assert "info_state.entries" in rendered


def test_info_shows_the_links_to_the_history_and_to_the_home_view():
    rendered = str(pages.info())
    assert "auth_state.username" in rendered
    assert "New download" in rendered
    assert f'["path"] : "{state.HOME_ROUTE}"' in rendered
    assert f'to:"{state.HISTORY_ROUTE}"' in rendered
    assert "LucideArrowLeft" in rendered
    assert "Sign out" in rendered


def test_login_dialog_asks_for_the_username_and_the_password():
    rendered = str(pages.login_dialog())
    assert 'name:"username"' in rendered
    assert 'name:"password"' in rendered
    assert 'type:"password"' in rendered
    assert "onSubmit" in rendered
    assert "auth_state.error" in rendered


def test_progress_shows_the_bar_or_the_status_while_the_percentage_is_unknown():
    rendered = str(pages.progress(HistoryState.entries[0]))
    assert "RadixThemesProgress" in rendered
    assert '["progress"]' in rendered
    assert '["progress_label"]' in rendered
    assert '"Downloading"' in rendered
    assert rendered.index("RadixThemesProgress") < rendered.index('"Downloading"')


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
