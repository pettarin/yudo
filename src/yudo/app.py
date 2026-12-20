"""The yudo Web application.

:copyright: Copyright (C) 2026 Alberto Pettarin
:license: GNU General Public License v3.0 (see the LICENSE file for details)
"""

import reflex as rx

from yudo import api, downloads
from yudo.pages import APP_NAME, index
from yudo.state import AuthState

# the REST API is served beneath the Web application, by the same backend
app = rx.App(api_transformer=api.api)
app.add_page(index, route="/", title=APP_NAME, on_load=AuthState.check_session)
# fail the downloads interrupted by the last stop, then delete the expired files regularly
app.register_lifespan_task(downloads.run_housekeeping)
