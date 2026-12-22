"""Formats and downloads of a URL, obtained with yt-dlp.

:copyright: Copyright (C) 2026 Alberto Pettarin
:license: GNU General Public License v3.0 (see the LICENSE file for details)
"""

import logging
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import yt_dlp
from yt_dlp.utils import YoutubeDLError, sanitize_filename

DEFAULT_OUTPUT_TEMPLATE = "%(title).150B [%(id)s].%(ext)s"
ERROR_PREFIX = "ERROR: "
FILE_NAME_MAX_LENGTH = 150
FORMAT_ID_PATTERN = re.compile(r"[A-Za-z0-9_.-]+")
JS_RUNTIMES = ("deno", "node")
KIND_AUDIO = "audio"
KIND_VIDEO = "video"
KINDS = frozenset({KIND_AUDIO, KIND_VIDEO})
LABEL_SEPARATOR = " · "
NO_CODEC = "none"
SOCKET_TIMEOUT_SECONDS = 30
URL_MAX_LENGTH = 2048
URL_SCHEMES = frozenset({"http", "https"})

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Analysis:
    """The formats available for a URL.

    Attributes:
        audio_formats: The audio-only formats, the best quality first.
        duration_seconds: The duration, in seconds, if known.
        title: The title of the video.
        url: The URL.
        video_formats: The video formats, the best quality first.
    """

    audio_formats: list["Format"]
    duration_seconds: int | None
    title: str
    url: str
    video_formats: list["Format"]


@dataclass(frozen=True)
class Downloaded:
    """A downloaded file.

    Attributes:
        path: The path of the file.
        title: The title of the video.
    """

    path: Path
    title: str


@dataclass(frozen=True)
class Format:
    """A format that a video or an audio can be downloaded in.

    Attributes:
        audio_codec: The audio codec, or an empty string if there is no audio or it is unknown.
        bitrate_kbps: The bitrate, in kbit/s, if known.
        ext: The extension of the file.
        fps: The frames per second of the video, if known.
        has_audio: Whether the format has an audio stream.
        id: The identifier of the format, to ask for its download.
        label: The description of the format, to show it to the user.
        note: The note of the site about the format, if any.
        resolution: The width and the height of the video, like ``1920x1080``, if known.
        sample_rate_hz: The sample rate of the audio, in Hz, if known.
        size_bytes: The size of the file, in bytes, if known. It can be approximate.
        video_codec: The video codec, or an empty string if there is no video or it is unknown.
    """

    audio_codec: str
    bitrate_kbps: int | None
    ext: str
    fps: int | None
    has_audio: bool
    id: str
    label: str
    note: str
    resolution: str
    sample_rate_hz: int | None
    size_bytes: int | None
    video_codec: str


class YtdlpError(Exception):
    """Raised when yt-dlp cannot analyze or download a URL."""


def _audio_sort_key(info: dict[str, Any]) -> tuple[float, float]:
    """Get the quality of an audio format, to sort the formats.

    Args:
        info: The format, as described by yt-dlp.

    Returns:
        The bitrate and the sample rate.
    """
    return (_number(info, "abr") or _number(info, "tbr"), _number(info, "asr"))


def _check_info(info: dict[str, Any]) -> None:
    """Check that yt-dlp found one video that is not being broadcast.

    Args:
        info: The result of yt-dlp.

    Raises:
        YtdlpError: If the URL is the one of a playlist or of a live stream.
    """
    if info.get("_type") == "playlist" or "entries" in info:
        msg = "Playlists are not supported: use the URL of a single video."
        raise YtdlpError(msg)
    if info.get("is_live"):
        msg = "Live streams are not supported."
        raise YtdlpError(msg)


def _codec(info: dict[str, Any], key: str) -> str:
    """Get the short name of a codec of a format.

    Args:
        info: The format, as described by yt-dlp.
        key: The key of the codec: ``acodec`` or ``vcodec``.

    Returns:
        The name without the profile, like ``avc1`` for ``avc1.640028``,
        or an empty string if the stream is missing or its codec is unknown.
    """
    codec = info.get(key)
    if not codec or codec == NO_CODEC:
        return ""
    return str(codec).split(".")[0]


def _error(err: Exception) -> YtdlpError:
    """Convert an error of yt-dlp.

    Args:
        err: The error of yt-dlp.

    Returns:
        The error, with a message that can be shown to the user.
    """
    return YtdlpError(str(err).removeprefix(ERROR_PREFIX))


def _format(info: dict[str, Any], kind: str) -> Format:
    """Describe a format.

    Args:
        info: The format, as described by yt-dlp.
        kind: The kind of the format.

    Returns:
        The format.
    """
    audio_codec = _codec(info, "acodec")
    bitrate = round((_number(info, "abr") if kind == KIND_AUDIO else 0.0) or _number(info, "tbr"))
    ext = str(info.get("ext") or "")
    fps = round(_number(info, "fps"))
    has_audio = info.get("acodec") != NO_CODEC
    height = round(_number(info, "height"))
    note = str(info.get("format_note") or "")
    sample_rate = round(_number(info, "asr"))
    size = round(_number(info, "filesize") or _number(info, "filesize_approx"))
    video_codec = _codec(info, "vcodec")
    width = round(_number(info, "width"))
    resolution = f"{width}x{height}" if width and height else f"{height}p" if height else ""
    if kind == KIND_AUDIO:
        parts = [
            f"{bitrate} kbps" if bitrate else "",
            f"{sample_rate / 1000:g} kHz" if sample_rate else "",
            ext,
            audio_codec,
        ]
    else:
        parts = [
            resolution or "unknown resolution",
            f"{fps} fps" if fps else "",
            ext,
            video_codec,
            f"{bitrate} kbps" if bitrate else "",
        ]
    parts += [_size_label(size), note]
    if kind == KIND_VIDEO and not has_audio:
        parts.append("video only, best audio added")
    return Format(
        audio_codec=audio_codec,
        bitrate_kbps=bitrate or None,
        ext=ext,
        fps=fps or None,
        has_audio=has_audio,
        id=str(info.get("format_id") or ""),
        label=LABEL_SEPARATOR.join(part for part in parts if part),
        note=note,
        resolution=resolution,
        sample_rate_hz=sample_rate or None,
        size_bytes=size or None,
        video_codec=video_codec,
    )


def _formats(info: dict[str, Any], kind: str) -> list[Format]:
    """List the formats of a kind that a video can be downloaded in.

    Args:
        info: The video, as described by yt-dlp.
        kind: The kind of the formats: ``audio`` (audio only) or ``video``.

    Returns:
        The formats of the kind, the best quality first: for a video, the highest
        resolution, frame rate, and bitrate; for an audio, the highest bitrate and
        sample rate. Equal formats are in the order of preference of yt-dlp.
    """
    # yt-dlp lists the formats from the worst to the best
    candidates = [fmt for fmt in reversed(info.get("formats") or []) if _is_kind(fmt, kind)]
    candidates.sort(key=_audio_sort_key if kind == KIND_AUDIO else _video_sort_key, reverse=True)
    return [_format(fmt, kind) for fmt in candidates]


def _is_kind(info: dict[str, Any], kind: str) -> bool:
    """Check whether a format is of a kind.

    Args:
        info: The format, as described by yt-dlp.
        kind: The kind.

    Returns:
        For ``audio``, whether the format has an audio stream and no video stream.
        For ``video``, whether it has a video stream. A stream whose codec is unknown
        is assumed to exist. A format without streams, like a storyboard, is of no kind,
        and so is a format whose identifier cannot be passed to ``download``.
    """
    has_audio = info.get("acodec") != NO_CODEC
    has_video = info.get("vcodec") != NO_CODEC
    if not FORMAT_ID_PATTERN.fullmatch(str(info.get("format_id") or "")):
        return False
    return has_audio and not has_video if kind == KIND_AUDIO else has_video


def _number(info: dict[str, Any], key: str) -> float:
    """Get a numeric field of a format.

    Args:
        info: The format, as described by yt-dlp.
        key: The key of the field.

    Returns:
        The number, or zero if it is missing or not a number.
    """
    value = info.get(key)
    return float(value) if isinstance(value, int | float) else 0.0


def _options() -> dict[str, Any]:
    """Get the options of yt-dlp common to the analysis and to the download.

    Returns:
        The options. A playlist is never expanded: at most its first entry is read,
        so that ``_check_info`` can refuse it quickly.
    """
    return {
        "extract_flat": "in_playlist",
        "js_runtimes": {runtime: {} for runtime in JS_RUNTIMES},
        "logger": logger,
        "match_filter": _refuse_live,
        "noplaylist": True,
        "noprogress": True,
        "playlistend": 1,
        "quiet": True,
        "socket_timeout": SOCKET_TIMEOUT_SECONDS,
    }


def _refuse_live(info: dict[str, Any], *, incomplete: bool = False) -> str | None:
    """Tell yt-dlp not to download a live stream, which has no end.

    Args:
        info: The video, as described by yt-dlp.
        incomplete: Whether the description is still incomplete.

    Returns:
        The reason for skipping the video, or None to download it.
    """
    return "Live streams are not supported." if info.get("is_live") else None


def _size_label(size: int) -> str:
    """Describe the size of a file.

    Args:
        size: The size, in bytes, or zero if unknown.

    Returns:
        The size in MB, or in kB if it is smaller than 1 MB, or an empty string.
    """
    if not size:
        return ""
    if size < 10**6:
        return f"{max(size // 10**3, 1)} kB"
    return f"{size / 10**6:.1f} MB"


def _undouble_extension(path: Path) -> Path:
    """Rename a file like ``name.mp3.mp3``, when the user typed the extension too.

    Args:
        path: The path of the file.

    Returns:
        The path of the file, renamed if its extension was repeated.
    """
    inner = Path(path.stem)
    if not path.suffix or not inner.stem or inner.suffix.lower() != path.suffix.lower():
        return path
    return path.rename(path.with_name(path.stem))


def _video_sort_key(info: dict[str, Any]) -> tuple[float, float, float, float]:
    """Get the quality of a video format, to sort the formats.

    Args:
        info: The format, as described by yt-dlp.

    Returns:
        The height, the width, the frames per second, and the bitrate.
    """
    return (
        _number(info, "height"),
        _number(info, "width"),
        _number(info, "fps"),
        _number(info, "tbr"),
    )


def analyze(url: str) -> Analysis:
    """List the formats that a URL can be downloaded in.

    Args:
        url: The URL of a video.

    Returns:
        The video formats and the audio-only formats, the best quality first:
        for a video, the highest resolution, frame rate, and bitrate; for an audio,
        the highest bitrate and sample rate. Equal formats are in the order
        of preference of yt-dlp. A URL can have no format of one of the two kinds.

    Raises:
        ValueError: If the URL is not valid.
        YtdlpError: If yt-dlp cannot analyze the URL, or it has no format.
    """
    url = validate_url(url)
    try:
        with yt_dlp.YoutubeDL(_options()) as ydl:
            info = ydl.extract_info(url, download=False)
    except YoutubeDLError as err:
        raise _error(err) from err
    _check_info(info)
    audio_formats = _formats(info, KIND_AUDIO)
    video_formats = _formats(info, KIND_VIDEO)
    if not audio_formats and not video_formats:
        msg = "No format is available."
        raise YtdlpError(msg)
    duration = round(_number(info, "duration"))
    return Analysis(
        audio_formats=audio_formats,
        duration_seconds=duration or None,
        title=str(info.get("title") or ""),
        url=url,
        video_formats=video_formats,
    )


def download(
    url: str, kind: str, format_id: str, directory: Path, file_name: str = ""
) -> Downloaded:
    """Download a URL in a format.

    A video format without an audio stream is merged with the best audio stream.

    Args:
        url: The URL of a video.
        kind: The kind of the format: ``audio`` (audio only) or ``video``.
        format_id: The identifier of the format, among the ones listed by ``analyze``.
        directory: The directory to download the file into, created if missing.
        file_name: The name of the file, without the extension,
            or an empty string to name it after the title of the video.

    Returns:
        The downloaded file.

    Raises:
        ValueError: If the URL, the kind, the identifier of the format,
            or the name of the file is not valid.
        YtdlpError: If yt-dlp cannot download the URL.
    """
    format_id = validate_format_id(format_id)
    kind = validate_kind(kind)
    url = validate_url(url)
    name = validate_file_name(file_name)
    options = _options() | {
        "format": f"{format_id}+bestaudio/{format_id}" if kind == KIND_VIDEO else format_id,
        "outtmpl": {
            "default": name.replace("%", "%%") + ".%(ext)s" if name else DEFAULT_OUTPUT_TEMPLATE
        },
        "paths": {"home": str(directory)},
    }
    try:
        with yt_dlp.YoutubeDL(options) as ydl:
            info = ydl.extract_info(url, download=True)
    except YoutubeDLError as err:
        raise _error(err) from err
    _check_info(info)
    files = info.get("requested_downloads") or []
    if not files:
        msg = "No file was downloaded."
        raise YtdlpError(msg)
    path = Path(files[0]["filepath"])
    return Downloaded(
        path=_undouble_extension(path) if name else path,
        title=str(info.get("title") or ""),
    )


def validate_file_name(file_name: str) -> str:
    """Check the name that the user chose for a file.

    Args:
        file_name: The name of the file, possibly empty.

    Returns:
        The name without the characters that are not safe in the name of a file,
        like the path separators, or an empty string.

    Raises:
        ValueError: If the name is too long.
    """
    name = str(sanitize_filename(file_name.strip())).lstrip(".")
    if len(name) > FILE_NAME_MAX_LENGTH:
        msg = f"The file name must be at most {FILE_NAME_MAX_LENGTH} characters long."
        raise ValueError(msg)
    return name


def validate_format_id(format_id: str) -> str:
    """Check the identifier of a format.

    Args:
        format_id: The identifier of the format.

    Returns:
        The identifier.

    Raises:
        ValueError: If the identifier has characters that the identifiers do not have,
            like the operators that select the formats in yt-dlp.
    """
    if not FORMAT_ID_PATTERN.fullmatch(format_id):
        msg = "The format is not valid."
        raise ValueError(msg)
    return format_id


def validate_kind(kind: str) -> str:
    """Check the kind of the formats.

    Args:
        kind: The kind.

    Returns:
        The kind.

    Raises:
        ValueError: If the kind is neither ``audio`` nor ``video``.
    """
    if kind not in KINDS:
        msg = f"The kind must be {KIND_AUDIO!r} or {KIND_VIDEO!r}."
        raise ValueError(msg)
    return kind


def validate_url(url: str) -> str:
    """Check the URL of a video.

    Args:
        url: The URL.

    Returns:
        The URL, without the surrounding spaces.

    Raises:
        ValueError: If the URL is not an HTTP or HTTPS one, or it is too long.
    """
    url = url.strip()
    try:
        parts = urlsplit(url)
        is_valid = parts.scheme in URL_SCHEMES and bool(parts.netloc)
    except ValueError:
        is_valid = False
    if not is_valid or len(url) > URL_MAX_LENGTH:
        msg = "The URL must start with http:// or https://."
        raise ValueError(msg)
    return url
