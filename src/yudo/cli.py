"""Command line tool to administer yudo.

:copyright: Copyright (C) 2026 Alberto Pettarin
:license: GNU General Public License v3.0 (see the LICENSE file for details)
"""

import argparse
import getpass
import sys
from collections.abc import Sequence

from yudo import auth

ADD_USER_COMMAND = "add-user"
PROGRAM_NAME = "yudo-admin"


def _add_user(username: str, password: str | None) -> int:
    """Create a user, asking for the password if it is not given.

    Args:
        username: The username.
        password: The password, or None to ask for it.

    Returns:
        The exit code: 0 if the user was created, otherwise 1.
    """
    if password is None:
        password = getpass.getpass("Password: ")
        if getpass.getpass("Repeat password: ") != password:
            print("Error: the passwords do not match", file=sys.stderr)
            return 1
    try:
        auth.create_user(username, password)
    except ValueError as err:
        print(f"Error: {err}", file=sys.stderr)
        return 1
    print(f"Created user {username!r}")
    return 0


def _build_parser() -> argparse.ArgumentParser:
    """Build the parser of the command line arguments.

    Returns:
        The parser.
    """
    parser = argparse.ArgumentParser(prog=PROGRAM_NAME, description="Administer yudo.")
    subparsers = parser.add_subparsers(dest="command", required=True)
    add_user = subparsers.add_parser(ADD_USER_COMMAND, help="create a user")
    add_user.add_argument("username", help="the username")
    add_user.add_argument(
        "--password",
        help="the password (default: ask for it; prefer that, as arguments are "
        "visible to other users and saved in the shell history)",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Run the command line tool.

    Args:
        argv: The command line arguments, or None to use ``sys.argv``.

    Returns:
        The exit code.
    """
    args = _build_parser().parse_args(argv)
    return _add_user(args.username, args.password)
