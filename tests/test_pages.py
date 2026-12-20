"""Tests for the pages of the Web application.

:copyright: Copyright (C) 2026 Alberto Pettarin
:license: GNU General Public License v3.0 (see the LICENSE file for details)
"""

import reflex as rx

from yudo import api, pages
from yudo.app import app


def test_app_serves_the_api_beneath_the_web_application():
    assert app.api_transformer is api.api


def test_app_serves_the_index_page():
    assert isinstance(app, rx.App)
    assert app.router("/") == "index"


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
