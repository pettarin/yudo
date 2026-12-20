"""REST API of yudo, served beneath the Web application.

:copyright: Copyright (C) 2026 Alberto Pettarin
:license: GNU General Public License v3.0 (see the LICENSE file for details)
"""

import asyncio

from starlette.applications import Starlette
from starlette.endpoints import HTTPEndpoint
from starlette.exceptions import HTTPException
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Mount, Route

from yudo import auth

API_PREFIX = "/api/v1"
AUTH_PATH = "/auth"
BEARER_SCHEME = "Bearer"
INTERNAL_ERROR = "Internal Server Error"
INVALID_BODY_ERROR = 'The body must be a JSON object with the "username" and "password" strings.'
INVALID_CREDENTIALS_ERROR = "Invalid username or password."
INVALID_TOKEN_ERROR = "Missing, invalid, or expired token."
NO_STORE_HEADERS = {"Cache-Control": "no-store"}


class AuthEndpoint(HTTPEndpoint):
    """The tokens that authenticate the clients of the API."""

    async def delete(self, request: Request) -> Response:
        """Revoke the token that authenticates the request.

        Args:
            request: The request, with the token in the ``Authorization`` header.

        Returns:
            An empty response.

        Raises:
            HTTPException: With status 401, if the token is not valid.
        """
        require_user(request)
        auth.delete_session(_get_bearer_token(request))
        return Response(status_code=204, headers=NO_STORE_HEADERS)

    async def post(self, request: Request) -> JSONResponse:
        """Exchange the credentials of a user for a token.

        Args:
            request: The request, whose body is a JSON object
                with the ``username`` and ``password`` strings.

        Returns:
            The token, its type, and the number of seconds it is valid for,
            named as in an OAuth 2.0 token response.

        Raises:
            HTTPException: With status 400 if the body is malformed,
                or 401 if the credentials are not valid.
        """
        try:
            body = await request.json()
        except (RecursionError, ValueError) as err:
            raise HTTPException(status_code=400, detail=INVALID_BODY_ERROR) from err
        if not isinstance(body, dict):
            raise HTTPException(status_code=400, detail=INVALID_BODY_ERROR)
        username = body.get("username")
        password = body.get("password")
        if not isinstance(username, str) or not isinstance(password, str):
            raise HTTPException(status_code=400, detail=INVALID_BODY_ERROR)
        # hashing the password takes time: do not block the other requests meanwhile
        authenticated = await asyncio.to_thread(auth.authenticate, username, password)
        if authenticated is None:
            raise HTTPException(status_code=401, detail=INVALID_CREDENTIALS_ERROR)
        return JSONResponse(
            {
                "access_token": auth.create_session(authenticated),
                "expires_in": auth.SESSION_TTL_SECONDS,
                "token_type": BEARER_SCHEME,
            },
            headers=NO_STORE_HEADERS,
        )


async def _error_response(request: Request, exc: Exception) -> JSONResponse:
    """Render an error as JSON, like the other responses of the API.

    Args:
        request: The request that failed.
        exc: The error: only the detail of an ``HTTPException`` is disclosed.

    Returns:
        A response with the ``error`` message.
    """
    headers = dict(NO_STORE_HEADERS)
    if not isinstance(exc, HTTPException):
        return JSONResponse({"error": INTERNAL_ERROR}, status_code=500, headers=headers)
    headers.update(exc.headers or {})
    return JSONResponse({"error": exc.detail}, status_code=exc.status_code, headers=headers)


def _get_bearer_token(request: Request) -> str:
    """Get the token in the ``Authorization: Bearer <token>`` header of a request.

    Args:
        request: The request.

    Returns:
        The token, not checked yet.

    Raises:
        HTTPException: With status 401, if the header is missing or malformed.
    """
    scheme, _, token = request.headers.get("Authorization", "").partition(" ")
    token = token.strip()
    if scheme.lower() != BEARER_SCHEME.lower() or not token:
        raise _unauthorized()
    return token


def _unauthorized() -> HTTPException:
    """Build the error for a request without a valid token.

    Returns:
        An error with status 401, asking for a bearer token.
    """
    return HTTPException(
        status_code=401,
        detail=INVALID_TOKEN_ERROR,
        headers={"WWW-Authenticate": BEARER_SCHEME},
    )


def require_user(request: Request) -> str:
    """Get the user that a request is authenticated as.

    Every endpoint that needs an authenticated user must call it first.

    Args:
        request: The request, with the token in the ``Authorization`` header.

    Returns:
        The username.

    Raises:
        HTTPException: With status 401, if the token is missing, unknown, or expired.
    """
    username = auth.get_session_username(_get_bearer_token(request))
    if username is None:
        raise _unauthorized()
    return username


# Reflex mounts its own routes behind this application (see ``api_transformer``
# in ``yudo.app``), so the paths outside ``API_PREFIX`` reach the Web application.
api = Starlette(
    routes=[
        Mount(
            API_PREFIX,
            app=Starlette(
                exception_handlers={
                    Exception: _error_response,
                    HTTPException: _error_response,
                },
                routes=[Route(AUTH_PATH, AuthEndpoint)],
            ),
        ),
    ],
)
