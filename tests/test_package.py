"""Tests for the yudo package metadata.

:copyright: Copyright (C) 2026 Alberto Pettarin
:license: GNU General Public License v3.0 (see the LICENSE file for details)
"""

from importlib.metadata import version

import yudo


def test_version_matches_package_metadata():
    assert yudo.__version__ == version("yudo")
