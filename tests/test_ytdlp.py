"""Tests for the formats and the downloads obtained with yt-dlp.

:copyright: Copyright (C) 2026 Alberto Pettarin
:license: GNU General Public License v3.0 (see the LICENSE file for details)
"""

from pathlib import Path

import pytest
from yt_dlp.utils import DownloadError

from tests.conftest import TEST_URL
from yudo import ytdlp


def _formats_by_id(kind: str) -> dict[str, ytdlp.Format]:
    analysis = ytdlp.analyze(TEST_URL)
    formats = analysis.audio_formats if kind == ytdlp.KIND_AUDIO else analysis.video_formats
    return {fmt.id: fmt for fmt in formats}


def test_analyze_describes_the_audio_formats(fake_ytdlp):
    formats = _formats_by_id(ytdlp.KIND_AUDIO)
    assert formats["140"] == ytdlp.Format(
        audio_codec="mp4a",
        bitrate_kbps=130,
        details="m4a · mp4a · 3.1 MB · medium",
        ext="m4a",
        fps=None,
        has_audio=True,
        id="140",
        label="130 kbps · 44.1 kHz · m4a · mp4a · 3.1 MB · medium",
        note="medium",
        resolution="",
        sample_rate_hz=44100,
        size_bytes=3092880,
        summary="130 kbps · 44.1 kHz",
        video_codec="",
    )
    assert formats["139"].label == "49 kbps · 22.05 kHz · m4a · mp4a · 117 kB · low"
    assert formats["139"].summary == "49 kbps · 22.05 kHz"
    assert formats["139"].details == "m4a · mp4a · 117 kB · low"
    assert formats["249"].label == "49 kbps · 48 kHz · webm · opus · 1 kB"
    assert formats["249"].details == "webm · opus · 1 kB"
    assert formats["233"].label == "mp4 · Default, low"
    # neither the bitrate nor the sample rate is known
    assert formats["233"].summary == ""
    assert formats["233"].details == "mp4 · Default, low"
    assert formats["233"].bitrate_kbps is None


def test_analyze_describes_the_video(fake_ytdlp):
    analysis = ytdlp.analyze(f"  {TEST_URL}\n")
    assert analysis.duration_seconds == 19
    assert analysis.title == "Me at the zoo"
    assert analysis.url == TEST_URL


def test_analyze_describes_the_video_formats(fake_ytdlp):
    formats = _formats_by_id(ytdlp.KIND_VIDEO)
    assert formats["137"] == ytdlp.Format(
        audio_codec="",
        bitrate_kbps=4400,
        details="mp4 · avc1 · 4400 kbps · 120.0 MB",
        ext="mp4",
        fps=30,
        has_audio=False,
        id="137",
        label="1920x1080 · 30 fps · mp4 · avc1 · 4400 kbps · 120.0 MB · "
        "video only, best audio added",
        note="",
        resolution="1920x1080",
        sample_rate_hz=None,
        size_bytes=120000000,
        summary="1920x1080 · 30 fps",
        video_codec="avc1",
    )
    assert formats["18"].has_audio
    assert formats["18"].audio_codec == "mp4a"
    assert formats["18"].label == "320x240 · 15 fps · mp4 · avc1 · 267 kbps · 635 kB"
    assert formats["160"].label == (
        "192x144 · 15 fps · mp4 · avc1 · 83 kbps · 195 kB · 144p · video only, best audio added"
    )
    # the two rows do not tell that a video has no audio: the best audio is added anyway
    assert (formats["160"].summary, formats["160"].details) == (
        "192x144 · 15 fps",
        "mp4 · avc1 · 83 kbps · 195 kB · 144p",
    )
    assert (formats["18"].summary, formats["18"].details) == (
        "320x240 · 15 fps",
        "mp4 · avc1 · 267 kbps · 635 kB",
    )
    assert formats["hls-720"].label == "720p · mp4"
    assert formats["hls-720"].resolution == "720p"
    assert (formats["hls-720"].summary, formats["hls-720"].details) == ("720p", "mp4")
    assert formats["http-0"].label == "unknown resolution · flv"
    assert (formats["http-0"].summary, formats["http-0"].details) == ("unknown resolution", "flv")
    assert formats["http-0"].has_audio


def test_analyze_does_not_download(fake_ytdlp):
    ytdlp.analyze(TEST_URL)
    assert fake_ytdlp.calls == [(TEST_URL, False)]
    assert fake_ytdlp.options["js_runtimes"] == {"deno": {}, "node": {}}
    assert fake_ytdlp.options["noplaylist"] is True
    assert fake_ytdlp.options["playlistend"] == 1
    assert fake_ytdlp.options["quiet"] is True
    assert fake_ytdlp.options["socket_timeout"] == ytdlp.SOCKET_TIMEOUT_SECONDS


def test_analyze_lists_the_audio_formats_from_the_best(fake_ytdlp):
    formats = ytdlp.analyze(TEST_URL).audio_formats
    # same bitrate: the highest sample rate first; unknown bitrate: last
    assert [fmt.id for fmt in formats] == ["140", "249", "139", "233"]


@pytest.mark.parametrize(
    ("formats", "audio_ids", "video_ids"),
    [
        ([{"format_id": "18", "vcodec": "avc1", "acodec": "mp4a"}], [], ["18"]),
        ([{"format_id": "140", "vcodec": "none", "acodec": "mp4a"}], ["140"], []),
    ],
)
def test_analyze_lists_the_formats_of_the_only_kind_of_a_video(
    fake_ytdlp, formats, audio_ids, video_ids
):
    fake_ytdlp.info["formats"] = formats
    analysis = ytdlp.analyze(TEST_URL)
    assert [fmt.id for fmt in analysis.audio_formats] == audio_ids
    assert [fmt.id for fmt in analysis.video_formats] == video_ids


def test_analyze_lists_the_formats_of_the_two_kinds_with_one_request(fake_ytdlp):
    analysis = ytdlp.analyze(TEST_URL)
    audio_ids = {fmt.id for fmt in analysis.audio_formats}
    video_ids = {fmt.id for fmt in analysis.video_formats}
    assert audio_ids
    assert video_ids
    # the identifier of a format tells its kind
    assert audio_ids.isdisjoint(video_ids)
    assert fake_ytdlp.calls == [(TEST_URL, False)]


def test_analyze_lists_the_video_formats_from_the_best(fake_ytdlp):
    formats = ytdlp.analyze(TEST_URL).video_formats
    # same resolution: the highest frame rate, then the highest bitrate, first;
    # no storyboard, no audio-only format, no format whose identifier cannot be selected
    assert [fmt.id for fmt in formats] == ["299", "137", "hls-720", "18", "242", "160", "http-0"]


def test_analyze_prefers_the_formats_that_yt_dlp_prefers_when_they_are_equal(fake_ytdlp):
    fake_ytdlp.info["formats"] = [
        {"format_id": "worse", "vcodec": "vp9", "acodec": "none", "height": 720},
        {"format_id": "better", "vcodec": "av01", "acodec": "none", "height": 720},
    ]
    formats = ytdlp.analyze(TEST_URL).video_formats
    assert [fmt.id for fmt in formats] == ["better", "worse"]


def test_analyze_rejects_a_live_stream(fake_ytdlp):
    fake_ytdlp.info["is_live"] = True
    with pytest.raises(ytdlp.YtdlpError, match="Live streams"):
        ytdlp.analyze(TEST_URL)


@pytest.mark.parametrize("info", [{"_type": "playlist"}, {"entries": []}])
def test_analyze_rejects_a_playlist(fake_ytdlp, info):
    fake_ytdlp.info = info
    with pytest.raises(ytdlp.YtdlpError, match="Playlists"):
        ytdlp.analyze(TEST_URL)


def test_analyze_rejects_a_url_that_yt_dlp_cannot_analyze(fake_ytdlp):
    fake_ytdlp.error = DownloadError("ERROR: [generic] Unsupported URL")
    with pytest.raises(ytdlp.YtdlpError) as error:
        ytdlp.analyze(TEST_URL)
    assert str(error.value) == "[generic] Unsupported URL"


@pytest.mark.parametrize(
    "formats",
    [
        None,
        [],
        [{"format_id": "sb0", "vcodec": "none", "acodec": "none"}],
        [{"format_id": "dash video=1", "vcodec": "avc1", "acodec": "none"}],
    ],
)
def test_analyze_rejects_a_video_without_formats(fake_ytdlp, formats):
    fake_ytdlp.info["formats"] = formats
    with pytest.raises(ytdlp.YtdlpError, match="No format is available"):
        ytdlp.analyze(TEST_URL)


@pytest.mark.parametrize(
    "url",
    [
        "",
        "example.com/video",
        "file:///etc/passwd",
        "ftp://example.com/video",
        "http://",
        "http://[::1",
        "https://example.com/" + "a" * ytdlp.URL_MAX_LENGTH,
    ],
)
def test_analyze_rejects_an_invalid_url(fake_ytdlp, url):
    with pytest.raises(ValueError, match="URL"):
        ytdlp.analyze(url)
    assert fake_ytdlp.calls == []


def test_download_adds_the_best_audio_to_a_video(fake_ytdlp, tmp_path):
    ytdlp.download(TEST_URL, ytdlp.KIND_VIDEO, "137", tmp_path)
    assert fake_ytdlp.calls == [(TEST_URL, True)]
    assert fake_ytdlp.options["format"] == "137+bestaudio/137"
    assert fake_ytdlp.options["noplaylist"] is True


def test_download_does_not_add_a_video_to_an_audio(fake_ytdlp, tmp_path):
    ytdlp.download(TEST_URL, ytdlp.KIND_AUDIO, "140", tmp_path)
    assert fake_ytdlp.options["format"] == "140"


def test_download_does_not_listen_to_the_progress_by_default(fake_ytdlp, tmp_path):
    fake_ytdlp.progress = [{"status": "downloading"}]
    ytdlp.download(TEST_URL, ytdlp.KIND_VIDEO, "18", tmp_path / "a")
    assert "progress_hooks" not in fake_ytdlp.options
    ytdlp.download_quick(TEST_URL, ytdlp.KIND_VIDEO, "auto", "auto", "best", tmp_path / "b")
    assert "progress_hooks" not in fake_ytdlp.options


def test_download_does_not_repeat_the_extension_typed_by_the_user(fake_ytdlp, tmp_path):
    fake_ytdlp.ext = "m4a"
    downloaded = ytdlp.download(TEST_URL, ytdlp.KIND_AUDIO, "140", tmp_path, "song.M4A")
    assert downloaded.path == tmp_path / "song.M4A"
    assert [path.name for path in tmp_path.iterdir()] == ["song.M4A"]


def test_download_names_the_file_after_the_title_by_default(fake_ytdlp, tmp_path):
    directory = tmp_path / "new" / "directory"
    downloaded = ytdlp.download(TEST_URL, ytdlp.KIND_VIDEO, "18", directory)
    assert fake_ytdlp.options["outtmpl"] == {"default": ytdlp.DEFAULT_OUTPUT_TEMPLATE}
    assert downloaded == ytdlp.Downloaded(
        path=directory / "Me at the zoo [abc].mp4", title="Me at the zoo"
    )
    assert downloaded.path.read_bytes() == b"media"


@pytest.mark.parametrize(
    ("file_name", "expected"),
    [
        ("my video", "my video.mp4"),
        ("  my video  ", "my video.mp4"),
        ("100% zoo", "100% zoo.mp4"),
        ("%(title)s", "%(title)s.mp4"),
        ("..hidden", "hidden.mp4"),
        ("my.video.mov", "my.video.mov.mp4"),
    ],
)
def test_download_names_the_file_as_the_user_asks(fake_ytdlp, tmp_path, file_name, expected):
    downloaded = ytdlp.download(TEST_URL, ytdlp.KIND_VIDEO, "18", tmp_path, file_name)
    assert downloaded.path == tmp_path / expected
    assert downloaded.path.is_file()


@pytest.mark.parametrize("file_name", ["../../etc/passwd", "/etc/passwd", "a/b", "a\\b"])
def test_download_never_leaves_its_directory(fake_ytdlp, tmp_path, file_name):
    directory = tmp_path / "directory"
    downloaded = ytdlp.download(TEST_URL, ytdlp.KIND_VIDEO, "18", directory, file_name)
    assert downloaded.path.parent == directory
    assert [path.name for path in directory.iterdir()] == [downloaded.path.name]


@pytest.mark.parametrize(
    ("format", "quality", "selector", "sort", "codec", "bitrate"),
    [
        ("auto", "best", "ba/b", None, "best", "0"),
        ("auto", "128k", "ba[abr<=141]/ba[abr>141]/ba/b", ["abr:141"], "best", "128"),
        ("m4a", "best", "ba[acodec~='^(mp4a|aac)']/ba/b", None, "m4a", "0"),
        ("m4a", "96k", "ba[acodec~='^(mp4a|aac)'][abr<=106]/ba/b", None, "m4a", "96"),
        ("mp3", "192k", "ba[acodec~='^(mp3)'][abr<=211]/ba/b", None, "mp3", "192"),
        ("ogg", "best", "ba[acodec~='^(vorbis)']/ba/b", None, "vorbis", "0"),
    ],
)
def test_download_quick_extracts_the_audio_closest_to_the_options(
    fake_ytdlp, tmp_path, format, quality, selector, sort, codec, bitrate
):
    ytdlp.download_quick(TEST_URL, ytdlp.KIND_AUDIO, "auto", format, quality, tmp_path)
    assert fake_ytdlp.calls == [(TEST_URL, True)]
    assert fake_ytdlp.options["format"] == selector
    assert fake_ytdlp.options.get("format_sort") == sort
    assert fake_ytdlp.options["postprocessors"] == [
        {"key": "FFmpegExtractAudio", "preferredcodec": codec, "preferredquality": bitrate}
    ]
    assert "merge_output_format" not in fake_ytdlp.options
    assert fake_ytdlp.options["noplaylist"] is True


def test_download_quick_names_the_file_as_the_user_asks(fake_ytdlp, tmp_path):
    fake_ytdlp.ext = "mp3"
    downloaded = ytdlp.download_quick(
        TEST_URL, ytdlp.KIND_AUDIO, "auto", "mp3", "best", tmp_path, " song.mp3 "
    )
    assert downloaded == ytdlp.Downloaded(path=tmp_path / "song.mp3", title="Me at the zoo")
    assert [path.name for path in tmp_path.iterdir()] == ["song.mp3"]


def test_download_quick_names_the_file_after_the_title_by_default(fake_ytdlp, tmp_path):
    downloaded = ytdlp.download_quick(TEST_URL, ytdlp.KIND_VIDEO, "auto", "auto", "best", tmp_path)
    assert fake_ytdlp.options["outtmpl"] == {"default": ytdlp.DEFAULT_OUTPUT_TEMPLATE}
    assert downloaded.path == tmp_path / "Me at the zoo [abc].mp4"


def test_download_quick_rejects_a_playlist(fake_ytdlp, tmp_path):
    fake_ytdlp.info = {"_type": "playlist"}
    fake_ytdlp.skip_download = True
    with pytest.raises(ytdlp.YtdlpError, match="Playlists"):
        ytdlp.download_quick(TEST_URL, ytdlp.KIND_VIDEO, "auto", "auto", "best", tmp_path)


def test_download_quick_rejects_a_url_that_yt_dlp_cannot_download(fake_ytdlp, tmp_path):
    fake_ytdlp.error = DownloadError("ERROR: [generic] Unsupported URL")
    with pytest.raises(ytdlp.YtdlpError) as error:
        ytdlp.download_quick(TEST_URL, ytdlp.KIND_AUDIO, "auto", "auto", "best", tmp_path)
    assert str(error.value) == "[generic] Unsupported URL"


@pytest.mark.parametrize(
    ("arguments", "message"),
    [
        ({"url": "file:///etc/passwd"}, "URL"),
        ({"kind": "both"}, "kind"),
        ({"codec": "mpeg2"}, "codec of video must be one of: auto, h264, h265, vp9, av1"),
        ({"format": "avi"}, "format of video must be one of: auto, mp4, webm, mkv"),
        ({"quality": "4k"}, "quality of video must be one of: best, 2160p"),
        ({"kind": "audio", "codec": "vp9"}, "codec of audio must be one of: auto"),
        ({"kind": "audio", "format": "mp4"}, "format of audio must be one of: auto, m4a, mp3, ogg"),
        ({"kind": "audio", "quality": "720p"}, "quality of audio must be one of: best, 192k"),
        ({"file_name": "a" * 151}, "file name"),
    ],
)
def test_download_quick_rejects_invalid_values(fake_ytdlp, tmp_path, arguments, message):
    values = {
        "url": TEST_URL,
        "kind": ytdlp.KIND_VIDEO,
        "codec": "auto",
        "format": "auto",
        "quality": "best",
        "file_name": "",
    } | arguments
    with pytest.raises(ValueError, match=message):
        ytdlp.download_quick(
            values["url"],
            values["kind"],
            values["codec"],
            values["format"],
            values["quality"],
            tmp_path,
            values["file_name"],
        )
    assert fake_ytdlp.calls == []


@pytest.mark.parametrize(
    ("codec", "format", "quality", "selector", "sort", "container"),
    [
        ("auto", "auto", "best", "bv*+ba/b", None, None),
        (
            "h264",
            "auto",
            "720p",
            "bv*[height<=720]+ba/b[height<=720]/bv*[height>720]+ba/b[height>720]/bv*+ba/b",
            ["vcodec:h264", "res:720"],
            None,
        ),
        ("av1", "mkv", "best", "bv*+ba/b", ["vcodec:av01"], "mkv"),
        ("auto", "mp4", "best", "bv*+ba/b", ["res", "fps", "ext:mp4:m4a"], "mp4"),
        (
            "h265",
            "mp4",
            "1080p",
            "bv*[height<=1080]+ba/b[height<=1080]/bv*[height>1080]+ba/b[height>1080]/bv*+ba/b",
            ["vcodec:h265", "res:1080", "fps", "ext:mp4:m4a"],
            "mp4",
        ),
        (
            "vp9",
            "webm",
            "best",
            "bv*[ext=webm]+ba[ext=webm]/b[ext=webm]/bv*+ba/b",
            ["vcodec:vp9"],
            None,
        ),
        (
            "auto",
            "webm",
            "480p",
            "bv*[ext=webm][height<=480]+ba[ext=webm]/b[ext=webm][height<=480]/"
            "bv*[ext=webm][height>480]+ba[ext=webm]/b[ext=webm][height>480]/"
            "bv*[ext=webm]+ba[ext=webm]/b[ext=webm]/"
            "bv*[height<=480]+ba/b[height<=480]/bv*[height>480]+ba/b[height>480]/bv*+ba/b",
            ["res:480"],
            None,
        ),
    ],
)
def test_download_quick_takes_the_video_closest_to_the_options(
    fake_ytdlp, tmp_path, codec, format, quality, selector, sort, container
):
    ytdlp.download_quick(TEST_URL, ytdlp.KIND_VIDEO, codec, format, quality, tmp_path)
    assert fake_ytdlp.calls == [(TEST_URL, True)]
    assert fake_ytdlp.options["format"] == selector
    assert fake_ytdlp.options.get("format_sort") == sort
    # the streams are stored in the container, never converted
    assert fake_ytdlp.options.get("merge_output_format") == container
    assert fake_ytdlp.options.get("postprocessors") == (
        [{"key": "FFmpegVideoRemuxer", "preferedformat": container}] if container else None
    )


def test_download_raises_the_error_of_the_progress_as_it_is(fake_ytdlp, tmp_path):
    class StopError(Exception):
        pass

    def stop(progress):
        raise StopError

    fake_ytdlp.progress = [{"status": "downloading"}]
    with pytest.raises(StopError):
        ytdlp.download(TEST_URL, ytdlp.KIND_VIDEO, "18", tmp_path, on_progress=stop)
    assert not tmp_path.exists() or list(tmp_path.iterdir()) == []


def test_download_rejects_a_live_stream(fake_ytdlp, tmp_path):
    fake_ytdlp.info["is_live"] = True
    fake_ytdlp.skip_download = True
    with pytest.raises(ytdlp.YtdlpError, match="Live streams"):
        ytdlp.download(TEST_URL, ytdlp.KIND_VIDEO, "18", tmp_path)
    assert fake_ytdlp.options["match_filter"] is ytdlp._refuse_live


def test_download_rejects_a_playlist(fake_ytdlp, tmp_path):
    fake_ytdlp.info = {"_type": "playlist", "entries": []}
    fake_ytdlp.skip_download = True
    with pytest.raises(ytdlp.YtdlpError, match="Playlists"):
        ytdlp.download(TEST_URL, ytdlp.KIND_VIDEO, "18", tmp_path)


def test_download_rejects_a_too_long_file_name(fake_ytdlp, tmp_path):
    with pytest.raises(ValueError, match="file name"):
        ytdlp.download(TEST_URL, ytdlp.KIND_VIDEO, "18", tmp_path, "a" * 151)
    assert fake_ytdlp.calls == []


def test_download_rejects_a_url_that_yt_dlp_cannot_download(fake_ytdlp, tmp_path):
    fake_ytdlp.error = DownloadError("ERROR: Requested format is not available")
    with pytest.raises(ytdlp.YtdlpError) as error:
        ytdlp.download(TEST_URL, ytdlp.KIND_VIDEO, "18", tmp_path)
    assert str(error.value) == "Requested format is not available"


@pytest.mark.parametrize("format_id", ["", "18+140", "best/worst", "18[height>100]", "1 8", "a,b"])
def test_download_rejects_an_invalid_format(fake_ytdlp, tmp_path, format_id):
    with pytest.raises(ValueError, match="format"):
        ytdlp.download(TEST_URL, ytdlp.KIND_VIDEO, format_id, tmp_path)
    assert fake_ytdlp.calls == []


def test_download_rejects_an_invalid_kind(fake_ytdlp, tmp_path):
    with pytest.raises(ValueError, match="kind"):
        ytdlp.download(TEST_URL, "both", "18", tmp_path)
    assert fake_ytdlp.calls == []


def test_download_rejects_an_invalid_url(fake_ytdlp, tmp_path):
    with pytest.raises(ValueError, match="URL"):
        ytdlp.download("file:///etc/passwd", ytdlp.KIND_VIDEO, "18", tmp_path)
    assert fake_ytdlp.calls == []


@pytest.mark.parametrize("quick", [False, True])
def test_download_reports_its_progress(fake_ytdlp, tmp_path, quick):
    fake_ytdlp.progress = [
        {"status": "downloading", "downloaded_bytes": 0, "total_bytes": 2000},
        {
            "status": "downloading",
            "downloaded_bytes": 500,
            "total_bytes": 2000,
            "speed": 1234.5,
            "eta": 1.4,
        },
        # the size can be an estimate, which the download can exceed
        {"status": "downloading", "downloaded_bytes": 900, "total_bytes_estimate": 800.0},
        # nothing is known, e.g. for a stream that ffmpeg downloads
        {"status": "downloading", "speed": None, "eta": None},
        {"status": "finished", "downloaded_bytes": 2000, "total_bytes": 2000},
        {"status": "error"},
    ]
    progress = []
    if quick:
        ytdlp.download_quick(
            TEST_URL, ytdlp.KIND_VIDEO, "auto", "auto", "best", tmp_path, "", progress.append
        )
    else:
        ytdlp.download(TEST_URL, ytdlp.KIND_VIDEO, "18", tmp_path, "", progress.append)
    assert progress == [
        ytdlp.Progress(eta_seconds=None, percent=0, speed_bytes_per_second=None),
        ytdlp.Progress(eta_seconds=1, percent=25, speed_bytes_per_second=1234),
        ytdlp.Progress(eta_seconds=None, percent=100, speed_bytes_per_second=None),
        ytdlp.Progress(eta_seconds=None, percent=None, speed_bytes_per_second=None),
        ytdlp.Progress(eta_seconds=None, percent=100, speed_bytes_per_second=None),
    ]


def test_download_reports_that_nothing_was_downloaded(fake_ytdlp, tmp_path):
    fake_ytdlp.skip_download = True
    with pytest.raises(ytdlp.YtdlpError, match="No file"):
        ytdlp.download(TEST_URL, ytdlp.KIND_VIDEO, "18", tmp_path)


def test_quick_options_have_defaults_among_them():
    assert ytdlp.DEFAULT_CODEC in ytdlp.VIDEO_CODECS
    assert ytdlp.DEFAULT_FORMAT in ytdlp.AUDIO_FORMATS
    assert ytdlp.DEFAULT_FORMAT in ytdlp.VIDEO_FORMATS
    assert ytdlp.DEFAULT_QUALITY in ytdlp.AUDIO_QUALITIES
    assert ytdlp.DEFAULT_QUALITY in ytdlp.VIDEO_QUALITIES
    # every audio format but the default one is the format of a codec
    assert set(ytdlp.AUDIO_NATIVE_CODECS) == set(ytdlp.AUDIO_FORMATS) - {ytdlp.DEFAULT_FORMAT}
    assert ytdlp.WEBM in ytdlp.VIDEO_FORMATS


@pytest.mark.parametrize(
    ("info", "expected"),
    [
        ({"is_live": True}, "Live streams are not supported."),
        ({"is_live": False}, None),
        ({}, None),
    ],
)
def test_refuse_live_skips_the_live_streams_only(info, expected):
    assert ytdlp._refuse_live(info, incomplete=True) == expected


@pytest.mark.parametrize(
    ("size", "expected"),
    [
        (0, ""),
        (1, "1 kB"),
        (999_999, "999 kB"),
        (1_000_000, "1.0 MB"),
        (999_900_000, "999.9 MB"),
        (1_000_000_000, "1.00 GB"),
        (1_250_000_000, "1.25 GB"),
    ],
)
def test_size_label(size, expected):
    assert ytdlp.size_label(size) == expected


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("song.mp3.mp3", "song.mp3"),
        ("song.MP3.mp3", "song.MP3"),
        ("song.mp3", "song.mp3"),
        ("song.wav.mp3", "song.wav.mp3"),
        (".mp3.mp3", ".mp3.mp3"),
        ("song", "song"),
    ],
)
def test_undouble_extension(tmp_path, name, expected):
    path = tmp_path / name
    path.write_bytes(b"media")
    assert ytdlp._undouble_extension(path) == tmp_path / expected
    assert [item.name for item in tmp_path.iterdir()] == [expected]


@pytest.mark.parametrize(
    ("file_name", "expected"), [("", ""), ("   ", ""), ("...", ""), ("a" * 150, "a" * 150)]
)
def test_validate_file_name(file_name, expected):
    assert ytdlp.validate_file_name(file_name) == expected


def test_validate_file_name_removes_the_path_separators():
    assert "/" not in ytdlp.validate_file_name("a/b")
    assert Path(ytdlp.validate_file_name("../a")).name == ytdlp.validate_file_name("../a")
