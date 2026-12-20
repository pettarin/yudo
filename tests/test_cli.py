"""Tests for the command line tool.

:copyright: Copyright (C) 2026 Alberto Pettarin
:license: GNU General Public License v3.0 (see the LICENSE file for details)
"""

import pytest

from yudo import auth, cli


def test_add_user_asks_for_the_password(mocker, capsys):
    getpass = mocker.patch("getpass.getpass", return_value="secret")
    assert cli.main(["add-user", "alice"]) == 0
    assert getpass.call_count == 2
    assert auth.authenticate("alice", "secret") == "alice"
    assert "Created user 'alice'" in capsys.readouterr().out


def test_add_user_creates_the_user(capsys):
    assert cli.main(["add-user", "alice", "--password", "secret"]) == 0
    assert auth.authenticate("alice", "secret") == "alice"
    assert "Created user 'alice'" in capsys.readouterr().out


def test_add_user_rejects_a_taken_username(user, capsys):
    assert cli.main(["add-user", user, "--password", "secret"]) == 1
    assert "already exists" in capsys.readouterr().err


def test_add_user_rejects_an_empty_password(capsys):
    assert cli.main(["add-user", "alice", "--password", ""]) == 1
    assert "must not be empty" in capsys.readouterr().err


def test_add_user_rejects_passwords_that_do_not_match(mocker, capsys):
    mocker.patch("getpass.getpass", side_effect=["secret", "Secret"])
    assert cli.main(["add-user", "alice"]) == 1
    assert "do not match" in capsys.readouterr().err
    assert auth.authenticate("alice", "secret") is None


def test_main_requires_a_command(capsys):
    with pytest.raises(SystemExit) as exc_info:
        cli.main([])
    assert exc_info.value.code == 2
    assert "usage: yudo-admin" in capsys.readouterr().err
