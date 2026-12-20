"""Tests for the pages of the Web application.

:copyright: Copyright (C) 2026 Alberto Pettarin
:license: GNU General Public License v3.0 (see the LICENSE file for details)
"""

import reflex as rx

from yudo import api, downloads, pages, state
from yudo.app import app
from yudo.state import HistoryState


def _submit_handler(card: rx.Component) -> str:
    """Describe the event handler of the form in a card."""
    (form,) = card.children
    return str(form.event_triggers["on_submit"])


def test_analysis_form_asks_for_the_url_and_the_kind():
    rendered = str(pages.analysis_form())
    assert 'name:"url"' in rendered
    assert 'type:"url"' in rendered
    assert "RadioGroup.Root" in rendered
    assert 'name:"kind"' in rendered
    assert 'defaultValue:"video"' in rendered
    assert 'value:"video"' in rendered
    assert 'value:"audio"' in rendered
    assert "Audio only" in rendered
    assert "Analyze" in rendered
    assert "download_state.is_analyzing" in rendered
    assert "download_state.analysis_error" in rendered
    assert "DownloadState.analyze" in _submit_handler(pages.analysis_form())


def test_app_keeps_the_downloads_tidy():
    assert downloads.run_housekeeping in app.get_lifespan_tasks()


def test_app_serves_the_api_beneath_the_web_application():
    assert app.api_transformer is api.api


def test_app_serves_the_history_page():
    assert app.router(state.HISTORY_ROUTE) == "history"


def test_app_serves_the_index_page():
    assert isinstance(app, rx.App)
    assert app.router("/") == "index"


def test_download_form_asks_for_the_format_the_file_name_and_the_retention():
    rendered = str(pages.download_form())
    assert "download_state.analyzed_title" in rendered
    assert "download_state.formats" in rendered
    assert "RadioGroup.Root" in rendered
    assert 'name:"format"' in rendered
    assert 'name:"file_name"' in rendered
    assert "Checkbox" in rendered
    assert 'name:"retain"' in rendered
    assert "deleted 1 hour after" in rendered
    assert "Download" in rendered
    assert "download_state.download_error" in rendered
    assert "download_state.confirmation" in rendered
    assert "DownloadState.download" in _submit_handler(pages.download_form())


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
