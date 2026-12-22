"""REST API of yudo, served beneath the Web application.

:copyright: Copyright (C) 2026 Alberto Pettarin
:license: GNU General Public License v3.0 (see the LICENSE file for details)
"""

import asyncio
import dataclasses
import mimetypes
import os
import stat
from typing import Any

from starlette.applications import Starlette
from starlette.endpoints import HTTPEndpoint
from starlette.exceptions import HTTPException
from starlette.requests import Request
from starlette.responses import FileResponse, JSONResponse, Response
from starlette.routing import Mount, Route

from yudo import auth, downloads, ytdlp

API_PREFIX = "/api/v1"
AUTH_PATH = "/auth"
BEARER_SCHEME = "Bearer"
DOWNLOADS_PATH = "/downloads"
DOWNLOAD_PATH = DOWNLOADS_PATH + "/{download_id:int}"
FILE_GONE_ERROR = "The file of the download was deleted."
FILE_PATH = DOWNLOAD_PATH + "/file"
FORMATS_PATH = "/formats"
INTERNAL_ERROR = "Internal Server Error"
INVALID_BODY_ERROR = 'The body must be a JSON object with the "username" and "password" strings.'
INVALID_CREDENTIALS_ERROR = "Invalid username or password."
INVALID_DOWNLOAD_ERROR = (
    'The body must be a JSON object with the "url" and "kind" strings, either the "format_id" '
    'string or the optional "codec", "format", and "quality" strings, '
    'and optionally the "file_name" string and the "retain" boolean.'
)
INVALID_FORMATS_ERROR = 'The body must be a JSON object with the "url" string.'
INVALID_PAGINATION_ERROR = 'The "limit" and "offset" query parameters must be integers.'
INVALID_RETAIN_ERROR = 'The body must be a JSON object with the "retain" boolean only.'
INVALID_TOKEN_ERROR = "Missing, invalid, or expired token."
LIMIT_PARAM = "limit"
NOT_RETAINABLE_ERROR = 'The retention of the download cannot be changed: its status is "{status}".'
NO_FILE_ERROR = 'The download has no file: its status is "{status}".'
NO_STORE_HEADERS = {"Cache-Control": "no-store"}
OCTET_STREAM = "application/octet-stream"
OFFSET_PARAM = "offset"
STATUS_PARAM = "status"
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

    async def delete(self, request: Request) -> Response:
        """Delete a download and its file: if the download is running, it stops.

        Args:
            request: The request, with the identifier of the download in its path.

        Returns:
            An empty response.

        Raises:
            HTTPException: With status 401 if the token is not valid, or 404 if
                the download does not exist or it is the one of another user.
        """
        username = require_user(request)
        if not downloads.delete(username, request.path_params["download_id"]):
            raise HTTPException(status_code=404, detail=UNKNOWN_DOWNLOAD_ERROR)
        return Response(status_code=204, headers=NO_STORE_HEADERS)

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

    async def patch(self, request: Request) -> JSONResponse:
        """Change whether the file of a download is retained, instead of deleted after 1 hour.

        Args:
            request: The request, with the identifier of the download in its path,
                and a JSON object with the ``retain`` boolean as its body.

        Returns:
            The download, after the change.

        Raises:
            HTTPException: With status 400 if the body is malformed, 401 if the token
                is not valid, 404 if the download does not exist or it is the one
                of another user, or 409 if the download failed or its file was deleted.
        """
        username = require_user(request)
        body = await _get_json_object(request, INVALID_RETAIN_ERROR)
        if set(body) != {"retain"} or not isinstance(body["retain"], bool):
            raise HTTPException(status_code=400, detail=INVALID_RETAIN_ERROR)
        try:
            download = downloads.set_retain(
                username, request.path_params["download_id"], body["retain"]
            )
        except downloads.NotRetainableError as err:
            raise HTTPException(
                status_code=409, detail=NOT_RETAINABLE_ERROR.format(status=err.status)
            ) from err
        if download is None:
            raise HTTPException(status_code=404, detail=UNKNOWN_DOWNLOAD_ERROR)
        return JSONResponse(_download_json(download), headers=NO_STORE_HEADERS)


class DownloadFileEndpoint(HTTPEndpoint):
    """The file of a download of the authenticated user."""

    async def get(self, request: Request) -> FileResponse:
        """Get the file of a completed download, as an attachment.

        A browser cannot add the token to the request of a file to save,
        so the session cookie of the Web application is accepted too.

        Args:
            request: The request, with the identifier of the download in its path,
                and optionally the ``Range`` header to get a part of the file.

        Returns:
            The file, or the requested part of it.

        Raises:
            HTTPException: With status 401 if neither the token nor the cookie is valid,
                404 if the download does not exist or it is the one of another user,
                409 if the download did not complete, or 410 if its file was deleted.
        """
        username = require_user(request, allow_cookie=True)
        download = downloads.get(username, request.path_params["download_id"])
        if download is None:
            raise HTTPException(status_code=404, detail=UNKNOWN_DOWNLOAD_ERROR)
        if download.status == downloads.STATUS_EXPIRED:
            raise HTTPException(status_code=410, detail=FILE_GONE_ERROR)
        if download.status != downloads.STATUS_COMPLETED:
            raise HTTPException(
                status_code=409, detail=NO_FILE_ERROR.format(status=download.status)
            )
        path = downloads.get_file_path(download)
        try:
            # the disk can be slow: do not block the other requests meanwhile
            stat_result = await asyncio.to_thread(os.stat, path)
        except OSError as err:
            raise HTTPException(status_code=410, detail=FILE_GONE_ERROR) from err
        if not stat.S_ISREG(stat_result.st_mode):
            raise HTTPException(status_code=410, detail=FILE_GONE_ERROR)
        return FileResponse(
            path,
            filename=path.name,
            headers=NO_STORE_HEADERS,
            media_type=mimetypes.guess_type(path.name)[0] or OCTET_STREAM,
            stat_result=stat_result,
        )


class DownloadsEndpoint(HTTPEndpoint):
    """The downloads of the authenticated user."""

    async def get(self, request: Request) -> JSONResponse:
        """List the downloads of the user.

        Args:
            request: The request, optionally with the query parameters ``status``
                (one or more statuses, repeated or separated by commas),
                ``limit`` (the maximum number of downloads),
                and ``offset`` (the number of downloads to skip).

        Returns:
            The downloads, the most recent first, the limit and the offset they
            were listed with, and the total number of downloads in the statuses.

        Raises:
            HTTPException: With status 400 if a query parameter is not valid,
                or 401 if the token is not valid.
        """
        username = require_user(request)
        statuses = [
            status.strip()
            for value in request.query_params.getlist(STATUS_PARAM)
            for status in value.split(",")
            if status.strip()
        ]
        limit = _get_int_param(request, LIMIT_PARAM)
        offset = _get_int_param(request, OFFSET_PARAM) or 0
        try:
            listed = downloads.list_for_user(
                username, statuses=statuses, limit=limit, offset=offset
            )
            total = downloads.count_for_user(username, statuses=statuses)
        except ValueError as err:
            raise HTTPException(status_code=400, detail=str(err)) from err
        return JSONResponse(
            {
                "downloads": [_download_json(download) for download in listed],
                "limit": limit,
                "offset": offset,
                "total": total,
            },
            headers=NO_STORE_HEADERS,
        )

    async def post(self, request: Request) -> JSONResponse:
        """Start the download of a URL, in background.

        The download is the one of a format listed for the URL, if the body has
        its ``format_id``; otherwise it is a quick download, of the format closest
        to the ``codec``, ``format``, and ``quality`` options.

        Args:
            request: The request, whose body is a JSON object with the ``url`` and ``kind``
                strings, either the ``format_id`` string or the optional ``codec``,
                ``format``, and ``quality`` strings, and optionally the ``file_name``
                string and the ``retain`` boolean.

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
        format_id = body.get("format_id", "")
        file_name = body.get("file_name", "")
        retain = body.get("retain", False)
        quick_options = {
            "codec": body.get("codec", ytdlp.DEFAULT_CODEC),
            "format": body.get("format", ytdlp.DEFAULT_FORMAT),
            "quality": body.get("quality", ytdlp.DEFAULT_QUALITY),
        }
        if (
            not isinstance(url, str)
            or not isinstance(kind, str)
            or not isinstance(format_id, str)
            or not isinstance(file_name, str)
            or not isinstance(retain, bool)
            or not all(isinstance(option, str) for option in quick_options.values())
            # a format is downloaded as it is: it has no options to be the closest to
            or ("format_id" in body and not quick_options.keys().isdisjoint(body))
        ):
            raise HTTPException(status_code=400, detail=INVALID_DOWNLOAD_ERROR)
        try:
            if "format_id" in body:
                download = downloads.create(
                    username, url, kind, format_id, file_name=file_name, retain=retain
                )
            else:
                download = downloads.create_quick(
                    username, url, kind, file_name=file_name, retain=retain, **quick_options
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
            request: The request, whose body is a JSON object with the ``url`` string.

        Returns:
            The title and the duration of the video, and its video formats
            and audio-only formats, the best quality first.

        Raises:
            HTTPException: With status 400 if the body is malformed, 401 if the token
                is not valid, or 422 if the URL cannot be analyzed.
        """
        require_user(request)
        body = await _get_json_object(request, INVALID_FORMATS_ERROR)
        url = body.get("url")
        if not isinstance(url, str):
            raise HTTPException(status_code=400, detail=INVALID_FORMATS_ERROR)
        try:
            # the analysis takes seconds: do not block the other requests meanwhile
            analysis = await asyncio.to_thread(ytdlp.analyze, url)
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


def _get_int_param(request: Request, name: str) -> int | None:
    """Get the integer value of a query parameter of a request.

    Args:
        request: The request.
        name: The name of the query parameter.

    Returns:
        The value, or None if the request does not have the query parameter.

    Raises:
        HTTPException: With status 400, if the value is not an integer.
    """
    value = request.query_params.get(name)
    if value is None:
        return None
    try:
        return int(value)
    except ValueError as err:
        raise HTTPException(status_code=400, detail=INVALID_PAGINATION_ERROR) from err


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


def get_file_route(download_id: int) -> str:
    """Get the path of the URL that serves the file of a download.

    Args:
        download_id: The identifier of the download.

    Returns:
        The path, from the root of the backend.
    """
    return f"{API_PREFIX}{DOWNLOADS_PATH}/{download_id}/file"


def require_user(request: Request, *, allow_cookie: bool = False) -> str:
    """Get the user that a request is authenticated as.

    Every endpoint that needs an authenticated user must call it first.

    Args:
        request: The request, with the token in the ``Authorization`` header.
        allow_cookie: Whether a request without the ``Authorization`` header
            can carry the token in the session cookie of the Web application.
            Only for the requests that change nothing, and that a browser
            sends by itself: the cookie is sent without the user asking for it.

    Returns:
        The username.

    Raises:
        HTTPException: With status 401, if the token is missing, unknown, or expired.
    """
    if allow_cookie and "Authorization" not in request.headers:
        token = request.cookies.get(auth.SESSION_COOKIE_NAME, "")
    else:
        token = _get_bearer_token(request)
    username = auth.get_session_username(token)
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
                    Route(FILE_PATH, DownloadFileEndpoint),
                    Route(FORMATS_PATH, FormatsEndpoint),
                ],
            ),
        ),
    ],
)
