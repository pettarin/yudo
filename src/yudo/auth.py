"""Users, passwords, and login sessions of yudo.

:copyright: Copyright (C) 2026 Alberto Pettarin
:license: GNU General Public License v3.0 (see the LICENSE file for details)
"""

import base64
import hashlib
import hmac
import secrets
import sqlite3
import time
from functools import cache

from yudo import db

PASSWORD_HASH_SCHEME = "scrypt"
SCRYPT_DKLEN = 32
SCRYPT_N = 2**14
SCRYPT_P = 1
SCRYPT_R = 8
SCRYPT_SALT_BYTES = 16
SESSION_COOKIE_NAME = "yudo_session"
SESSION_TOKEN_BYTES = 32
SESSION_TTL_SECONDS = 7 * 24 * 60 * 60


class UnknownUserError(LookupError):
    """Raised when a user does not exist."""


class UserExistsError(ValueError):
    """Raised when creating a user whose username is already taken."""


@cache
def _dummy_password_hash() -> str:
    """Get the hash checked when the user is unknown.

    Checking a password against it takes as long as checking the password
    of an existing user, so the response time does not reveal which
    usernames exist.

    Returns:
        A valid password hash that no password is expected to match.
    """
    return hash_password(secrets.token_urlsafe(SESSION_TOKEN_BYTES))


def _hash_token(token: str) -> str:
    """Hash a session token for storage in the DB.

    Args:
        token: The session token.

    Returns:
        The hexadecimal SHA-256 digest of the token.
    """
    return hashlib.sha256(token.encode()).hexdigest()


def authenticate(username: str, password: str) -> str | None:
    """Check the credentials of a user.

    Args:
        username: The username.
        password: The password.

    Returns:
        The username if the credentials are valid, otherwise None.
    """
    with db.connect() as connection:
        row = connection.execute(
            "SELECT username, password_hash FROM users WHERE username = ?",
            (username,),
        ).fetchone()
    if row is None:
        verify_password(password, _dummy_password_hash())
        return None
    stored_username, password_hash = row
    if not verify_password(password, password_hash):
        return None
    return str(stored_username)


def create_session(username: str) -> str:
    """Create a login session for a user, and delete the expired sessions.

    Args:
        username: The username.

    Returns:
        The session token: only its hash is stored in the DB.

    Raises:
        UnknownUserError: If the user does not exist.
    """
    token = secrets.token_urlsafe(SESSION_TOKEN_BYTES)
    now = int(time.time())
    with db.connect() as connection:
        connection.execute("DELETE FROM sessions WHERE expires_at <= ?", (now,))
        row = connection.execute("SELECT id FROM users WHERE username = ?", (username,)).fetchone()
        if row is None:
            msg = f"Unknown user: {username!r}"
            raise UnknownUserError(msg)
        connection.execute(
            "INSERT INTO sessions (token_hash, user_id, created_at, expires_at) "
            "VALUES (?, ?, ?, ?)",
            (_hash_token(token), row[0], now, now + SESSION_TTL_SECONDS),
        )
    return token


def create_user(username: str, password: str) -> None:
    """Create a user.

    Args:
        username: The username.
        password: The password.

    Raises:
        UserExistsError: If the username is already taken.
        ValueError: If the username or the password is empty.
    """
    if not username or not password:
        msg = "The username and the password must not be empty"
        raise ValueError(msg)
    password_hash = hash_password(password)
    try:
        with db.connect() as connection:
            connection.execute(
                "INSERT INTO users (username, password_hash, created_at) VALUES (?, ?, ?)",
                (username, password_hash, int(time.time())),
            )
    except sqlite3.IntegrityError as err:
        msg = f"User already exists: {username!r}"
        raise UserExistsError(msg) from err


def delete_session(token: str) -> None:
    """Delete a login session, if it exists.

    Args:
        token: The session token.
    """
    with db.connect() as connection:
        connection.execute("DELETE FROM sessions WHERE token_hash = ?", (_hash_token(token),))


def get_session_username(token: str) -> str | None:
    """Get the user that a login session belongs to.

    Args:
        token: The session token.

    Returns:
        The username, or None if the session does not exist or is expired.
    """
    if not token:
        return None
    with db.connect() as connection:
        row = connection.execute(
            "SELECT users.username FROM sessions "
            "JOIN users ON users.id = sessions.user_id "
            "WHERE sessions.token_hash = ? AND sessions.expires_at > ?",
            (_hash_token(token), int(time.time())),
        ).fetchone()
    return None if row is None else str(row[0])


def hash_password(password: str) -> str:
    """Hash a password with scrypt and a random salt.

    Args:
        password: The password.

    Returns:
        The hash, formatted as ``scrypt$n$r$p$salt$digest``,
        with the salt and the digest encoded in Base64.
    """
    salt = secrets.token_bytes(SCRYPT_SALT_BYTES)
    digest = hashlib.scrypt(
        password.encode(),
        salt=salt,
        n=SCRYPT_N,
        r=SCRYPT_R,
        p=SCRYPT_P,
        dklen=SCRYPT_DKLEN,
    )
    return "$".join(
        [
            PASSWORD_HASH_SCHEME,
            str(SCRYPT_N),
            str(SCRYPT_R),
            str(SCRYPT_P),
            base64.b64encode(salt).decode(),
            base64.b64encode(digest).decode(),
        ]
    )


def verify_password(password: str, password_hash: str) -> bool:
    """Check a password against a hash created by ``hash_password``.

    Args:
        password: The password.
        password_hash: The hash.

    Returns:
        Whether the password matches the hash. A malformed hash matches nothing.
    """
    try:
        scheme, n, r, p, salt, digest = password_hash.split("$")
        if scheme != PASSWORD_HASH_SCHEME:
            return False
        expected = base64.b64decode(digest, validate=True)
        actual = hashlib.scrypt(
            password.encode(),
            salt=base64.b64decode(salt, validate=True),
            n=int(n),
            r=int(r),
            p=int(p),
            dklen=len(expected),
        )
    except ValueError:
        return False
    return hmac.compare_digest(actual, expected)
