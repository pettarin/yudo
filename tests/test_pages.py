"""Tests for the pages of the Web application.

:copyright: Copyright (C) 2026 Alberto Pettarin
:license: GNU General Public License v3.0 (see the LICENSE file for details)
"""

import reflex as rx

from yudo import api, downloads, pages
from yudo.app import app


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


def test_header_shows_the_user_and_the_sign_out_button():
    rendered = str(pages.header())
    assert "auth_state.username" in rendered
    assert "auth_state.logout" in rendered
    assert "Sign out" in rendered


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
