"""The yudo Web application.

:copyright: Copyright (C) 2026 Alberto Pettarin
:license: GNU General Public License v3.0 (see the LICENSE file for details)
"""

import reflex as rx

from yudo import api, downloads
from yudo.pages import APP_NAME, HISTORY_TITLE, INFO_TITLE, history_page, index, info_page
from yudo.state import HISTORY_ROUTE, HOME_ROUTE, INFO_ROUTE, AuthState

# the REST API is served beneath the Web application, by the same backend
app = rx.App(api_transformer=api.api)
app.add_page(index, route=HOME_ROUTE, title=APP_NAME, on_load=AuthState.check_session)
app.add_page(
    history_page,
    route=HISTORY_ROUTE,
    title=f"{APP_NAME} - {HISTORY_TITLE}",
    on_load=AuthState.check_session,
)
app.add_page(
    info_page,
    route=f"{INFO_ROUTE}/[download_id]",
    title=f"{APP_NAME} - {INFO_TITLE}",
    on_load=AuthState.check_session,
)
# fail the downloads interrupted by the last stop, then delete the expired files regularly
app.register_lifespan_task(downloads.run_housekeeping)
