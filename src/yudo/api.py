"""REST API of yudo, served beneath the Web application.

:copyright: Copyright (C) 2026 Alberto Pettarin
:license: GNU General Public License v3.0 (see the LICENSE file for details)
"""

import asyncio
import dataclasses
from typing import Any

from starlette.applications import Starlette
from starlette.endpoints import HTTPEndpoint
from starlette.exceptions import HTTPException
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Mount, Route

from yudo import auth, downloads, ytdlp

API_PREFIX = "/api/v1"
AUTH_PATH = "/auth"
BEARER_SCHEME = "Bearer"
DOWNLOADS_PATH = "/downloads"
DOWNLOAD_PATH = DOWNLOADS_PATH + "/{download_id:int}"
FORMATS_PATH = "/formats"
INTERNAL_ERROR = "Internal Server Error"
INVALID_BODY_ERROR = 'The body must be a JSON object with the "username" and "password" strings.'
INVALID_CREDENTIALS_ERROR = "Invalid username or password."
INVALID_DOWNLOAD_ERROR = (
    'The body must be a JSON object with the "url", "kind", and "format_id" strings, '
    'and optionally the "file_name" string and the "retain" boolean.'
)
INVALID_FORMATS_ERROR = 'The body must be a JSON object with the "url" and "kind" strings.'
INVALID_TOKEN_ERROR = "Missing, invalid, or expired token."
NO_STORE_HEADERS = {"Cache-Control": "no-store"}
UNKNOWN_DOWNLOAD_ERROR = "Unknown download."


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
        body = await _get_json_object(request, INVALID_BODY_ERROR)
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


class DownloadEndpoint(HTTPEndpoint):
    """A download of the authenticated user."""

    async def get(self, request: Request) -> JSONResponse:
        """Get a download, to check its status.

        Args:
            request: The request, with the identifier of the download in its path.

        Returns:
            The download.

        Raises:
            HTTPException: With status 401 if the token is not valid, or 404 if
                the download does not exist or it is the one of another user.
        """
        download = downloads.get(require_user(request), request.path_params["download_id"])
        if download is None:
            raise HTTPException(status_code=404, detail=UNKNOWN_DOWNLOAD_ERROR)
        return JSONResponse(_download_json(download), headers=NO_STORE_HEADERS)


class DownloadsEndpoint(HTTPEndpoint):
    """The downloads of the authenticated user."""

    async def get(self, request: Request) -> JSONResponse:
        """List the downloads of the user.

        Args:
            request: The request.

        Returns:
            The downloads, the most recent first.

        Raises:
            HTTPException: With status 401, if the token is not valid.
        """
        return JSONResponse(
            {
                "downloads": [
                    _download_json(download)
                    for download in downloads.list_for_user(require_user(request))
                ]
            },
            headers=NO_STORE_HEADERS,
        )

    async def post(self, request: Request) -> JSONResponse:
        """Start the download of a URL, in background.

        Args:
            request: The request, whose body is a JSON object with the ``url``, ``kind``,
                and ``format_id`` strings, and optionally the ``file_name`` string
                and the ``retain`` boolean.

        Returns:
            The queued download, with its location to check its status.

        Raises:
            HTTPException: With status 400 if the body is malformed,
                or 401 if the token is not valid.
        """
        username = require_user(request)
        body = await _get_json_object(request, INVALID_DOWNLOAD_ERROR)
        url = body.get("url")
        kind = body.get("kind")
        format_id = body.get("format_id")
        file_name = body.get("file_name", "")
        retain = body.get("retain", False)
        if (
            not isinstance(url, str)
            or not isinstance(kind, str)
            or not isinstance(format_id, str)
            or not isinstance(file_name, str)
            or not isinstance(retain, bool)
        ):
            raise HTTPException(status_code=400, detail=INVALID_DOWNLOAD_ERROR)
        try:
            download = downloads.create(
                username, url, kind, format_id, file_name=file_name, retain=retain
            )
        except ValueError as err:
            raise HTTPException(status_code=400, detail=str(err)) from err
        downloads.start(download.id)
        return JSONResponse(
            _download_json(download),
            status_code=202,
            headers=NO_STORE_HEADERS | {"Location": f"{API_PREFIX}{DOWNLOADS_PATH}/{download.id}"},
        )


class FormatsEndpoint(HTTPEndpoint):
    """The formats that a URL can be downloaded in."""

    async def post(self, request: Request) -> JSONResponse:
        """List the formats that a URL can be downloaded in.

        Args:
            request: The request, whose body is a JSON object
                with the ``url`` and ``kind`` strings.

        Returns:
            The title and the duration of the video,
            and its formats of the kind, the best quality first.

        Raises:
            HTTPException: With status 400 if the body is malformed, 401 if the token
                is not valid, or 422 if the URL cannot be analyzed.
        """
        require_user(request)
        body = await _get_json_object(request, INVALID_FORMATS_ERROR)
        url = body.get("url")
        kind = body.get("kind")
        if not isinstance(url, str) or not isinstance(kind, str):
            raise HTTPException(status_code=400, detail=INVALID_FORMATS_ERROR)
        try:
            # the analysis takes seconds: do not block the other requests meanwhile
            analysis = await asyncio.to_thread(ytdlp.analyze, url, kind)
        except ValueError as err:
            raise HTTPException(status_code=400, detail=str(err)) from err
        except ytdlp.YtdlpError as err:
            raise HTTPException(status_code=422, detail=str(err)) from err
        return JSONResponse(dataclasses.asdict(analysis), headers=NO_STORE_HEADERS)


def _download_json(download: downloads.Download) -> dict[str, Any]:
    """Describe a download to its user.

    Args:
        download: The download.

    Returns:
        The fields of the download, without its user.
    """
    fields = dataclasses.asdict(download)
    del fields["username"]
    return fields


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


async def _get_json_object(request: Request, error: str) -> dict[str, Any]:
    """Get the JSON object in the body of a request.

    Args:
        request: The request.
        error: The message of the error, describing the expected body.

    Returns:
        The JSON object.

    Raises:
        HTTPException: With status 400, if the body is not a JSON object.
    """
    try:
        body = await request.json()
    except (RecursionError, ValueError) as err:
        raise HTTPException(status_code=400, detail=error) from err
    if not isinstance(body, dict):
        raise HTTPException(status_code=400, detail=error)
    return body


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
                routes=[
                    Route(AUTH_PATH, AuthEndpoint),
                    Route(DOWNLOAD_PATH, DownloadEndpoint),
                    Route(DOWNLOADS_PATH, DownloadsEndpoint),
                    Route(FORMATS_PATH, FormatsEndpoint),
                ],
            ),
        ),
    ],
)
