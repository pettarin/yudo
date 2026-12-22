"""Fixtures shared by the tests for yudo.

:copyright: Copyright (C) 2026 Alberto Pettarin
:license: GNU General Public License v3.0 (see the LICENSE file for details)
"""

import copy
from pathlib import Path
from typing import Any

import pytest
import yt_dlp

from yudo import auth, db, downloads, ytdlp

TEST_PASSWORD = "yudo"
TEST_URL = "https://example.com/watch?v=abc"
TEST_USERNAME = "yudo"

# Modelled on what yt-dlp returns for a YouTube video: the formats go from the worst
# to the best, the codec of a missing stream is "none", and not all the fields are known.
TEST_INFO: dict[str, Any] = {
    "duration": 19,
    "formats": [
        {"format_id": "sb0", "ext": "mhtml", "vcodec": "none", "acodec": "none", "height": 27},
        {
            "format_id": "233",
            "ext": "mp4",
            "vcodec": "none",
            "acodec": None,
            "format_note": "Default, low",
        },
        {
            "format_id": "139",
            "ext": "m4a",
            "vcodec": "none",
            "acodec": "mp4a.40.5",
            "abr": 49.14,
            "tbr": 49.14,
            "asr": 22050,
            "filesize": 117526,
            "format_note": "low",
        },
        {
            "format_id": "249",
            "ext": "webm",
            "vcodec": "none",
            "acodec": "opus",
            "abr": 49.14,
            "tbr": 49.14,
            "asr": 48000,
            "filesize_approx": 999,
        },
        {
            "format_id": "140",
            "ext": "m4a",
            "vcodec": "none",
            "acodec": "mp4a.40.2",
            "abr": 129.796,
            "tbr": 129.796,
            "asr": 44100,
            "filesize": 3092880,
            "format_note": "medium",
        },
        {
            "format_id": "160",
            "ext": "mp4",
            "vcodec": "avc1.4D400B",
            "acodec": "none",
            "width": 192,
            "height": 144,
            "fps": 15,
            "tbr": 82.513,
            "abr": 0,
            "filesize": 195278,
            "format_note": "144p",
        },
        {
            "format_id": "18",
            "ext": "mp4",
            "vcodec": "avc1.42001E",
            "acodec": "mp4a.40.2",
            "width": 320,
            "height": 240,
            "fps": 15,
            "tbr": 266.531,
            "asr": 44100,
            "filesize_approx": 635110,
        },
        {
            "format_id": "242",
            "ext": "webm",
            "vcodec": "vp9",
            "acodec": "none",
            "width": 320,
            "height": 240,
            "fps": 15,
            "tbr": 123.838,
        },
        {
            "format_id": "137",
            "ext": "mp4",
            "vcodec": "avc1.640028",
            "acodec": "none",
            "width": 1920,
            "height": 1080,
            "fps": 29.97,
            "tbr": 4400.5,
            "filesize": 120000000,
        },
        {
            "format_id": "299",
            "ext": "mp4",
            "vcodec": "avc1.64002A",
            "acodec": "none",
            "width": 1920,
            "height": 1080,
            "fps": 59.94,
            "tbr": 6600,
        },
        {"format_id": "dash video=1", "ext": "mp4", "vcodec": "avc1", "acodec": "none"},
        {"format_id": "hls-720", "ext": "mp4", "vcodec": None, "acodec": None, "height": 720},
        {"format_id": "http-0", "ext": "flv", "vcodec": None, "acodec": None},
    ],
    "id": "abc",
    "is_live": False,
    "title": "Me at the zoo",
}


class FakeYoutubeDL:
    """What the tests replace ``yt_dlp.YoutubeDL`` with, so that they need no network.

    Attributes:
        calls: The ``(url, download)`` arguments of the calls to ``extract_info``.
        error: The error that ``extract_info`` raises, or None.
        ext: The extension of the file that a download creates.
        info: The result of ``extract_info``.
        options: The options that the last instance was created with.
        progress: What a download reports to the progress hooks, before creating the file.
        skip_download: Whether a download creates no file, like for a refused video.
    """

    def __init__(self) -> None:
        self.calls: list[tuple[str, bool]] = []
        self.error: Exception | None = None
        self.ext = "mp4"
        self.info = copy.deepcopy(TEST_INFO)
        self.options: dict[str, Any] = {}
        self.progress: list[dict[str, Any]] = []
        self.skip_download = False

    def __call__(self, options: dict[str, Any]) -> "FakeYoutubeDL":
        self.options = options
        return self

    def __enter__(self) -> "FakeYoutubeDL":
        return self

    def __exit__(self, *args: object) -> None:
        return None

    def extract_info(self, url: str, download: bool = True) -> dict[str, Any]:
        self.calls.append((url, download))
        if self.error is not None:
            raise self.error
        if download:
            for status in self.progress:
                for hook in self.options.get("progress_hooks", []):
                    hook(status)
        if download and not self.skip_download:
            template = self.options["outtmpl"]["default"]
            if template == ytdlp.DEFAULT_OUTPUT_TEMPLATE:
                name = f"{self.info['title']} [{self.info['id']}].{self.ext}"
            else:
                name = template.replace("%(ext)s", self.ext).replace("%%", "%")
            path = Path(self.options["paths"]["home"]) / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"media")
            self.info["requested_downloads"] = [{"filepath": str(path)}]
        return self.info


@pytest.fixture(autouse=True)
def db_path(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Make every test use its own, initially missing, DB file."""
    path = tmp_path / "data" / "yudo.sqlite3"
    monkeypatch.setenv(db.DB_PATH_ENV_VAR, str(path))
    return path


@pytest.fixture(autouse=True)
def downloads_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Make every test use its own, initially missing, directory of the downloads."""
    path = tmp_path / "downloads"
    monkeypatch.setenv(downloads.DOWNLOADS_DIR_ENV_VAR, str(path))
    return path


@pytest.fixture
def fake_ytdlp(monkeypatch: pytest.MonkeyPatch) -> FakeYoutubeDL:
    """Replace yt-dlp with a fake that knows one video, and creates the downloaded files."""
    fake = FakeYoutubeDL()
    monkeypatch.setattr(yt_dlp, "YoutubeDL", fake)
    return fake


@pytest.fixture
def user() -> str:
    """Create the test user, and return its username."""
    auth.create_user(TEST_USERNAME, TEST_PASSWORD)
    return TEST_USERNAME
