# yudo

Self-hosted Web application to download video and audio files.


## Overview

`yudo` is a Web application, written in Python,
that allows an authenticated user to submit a link
to a video that
[yt-dlp](https://github.com/yt-dlp/yt-dlp)
can download,
and to download it, as a video file or as an audio-only file.

> [!NOTE]
> `yudo` is in the planning stage:
> this repository only contains the skeleton of the project.


## Planned Features

- User authentication
- Download a video from an URL supported by `yt-dlp`,
  choosing the quality and the output file name
- Download the audio only, e.g. in AAC/MP4, MP3, or OGG format
- Download history, with files deleted after about 1 hour
  unless marked as "to be retained"
- Download or delete the retained files
- Download the whole history and all the files


## Requirements

- Python 3.13 or later
- Docker with `docker compose`, to run the packaged application
- `nginx`, to proxy the application


## Documentation

- [Changelog](docs/CHANGELOG.md)
- [Development](docs/DEVELOPMENT.md)


## License

`yudo` is released under the terms of the
GNU General Public License v3.0 or later:
see the [LICENSE](LICENSE) file for details.
