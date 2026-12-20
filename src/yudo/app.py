"""The yudo Web application.

:copyright: Copyright (C) 2026 Alberto Pettarin
:license: GNU General Public License v3.0 (see the LICENSE file for details)
"""

import reflex as rx

from yudo.pages import APP_NAME, index
from yudo.state import AuthState

app = rx.App()
app.add_page(index, route="/", title=APP_NAME, on_load=AuthState.check_session)
