"""Reflex configuration of the yudo Web application.

Run ``reflex`` commands from the directory that contains this file.

:copyright: Copyright (C) 2026 Alberto Pettarin
:license: GNU General Public License v3.0 (see the LICENSE file for details)
"""

import reflex as rx

config = rx.Config(
    app_name="yudo",
    app_module_import="yudo.app",
    # the application is private: it has no sitemap to publish
    disable_plugins=[rx.plugins.SitemapPlugin],
    plugins=[rx.plugins.RadixThemesPlugin()],
    show_built_with_reflex=False,
    # a self-hosted application should not report its usage to third parties
    telemetry_enabled=False,
)
