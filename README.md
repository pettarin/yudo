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
> `yudo` is in the alpha stage:
> until version 1.0.0, its database is not migrated when its schema changes, but created again.


## Features

- User authentication: the application asks for a username and a password,
  and keeps the user signed in for 7 days
- Quick download of a URL supported by `yt-dlp`, in background, without analyzing it first:
  the type (video or audio only), the preferred video codec, the format, and the quality
  are options, and the closest thing that the site offers is downloaded
- Conversion of the audio of a quick download to M4A (AAC), MP3, or OGG (Vorbis),
  when the site does not offer it in that format
- Analysis of a URL: the available video formats and audio-only formats
  are listed in two panels, from the best quality to the worst
- Download of the URL in the format chosen after the analysis, in background;
  a video format without audio gets the best audio track added
- Optional name for the output file of every download
- Automatic deletion of the downloaded files after about 1 hour,
  unless marked as "to be retained": a choice that can be changed later, in the history
- Download history, as a table with the most recent download first, refreshed while
  the page is open: the status of each download (queued, downloading, completed, failed,
  or expired), and the progress, the speed, and the time left of the running ones
- For each download of the history: save its file (also by clicking its title),
  open the original URL, see its details in a page of its own, or delete it
- Deletion of a download and of its file, which also stops a download that is running
- Selection of several downloads in the history, to save their files or to delete them at once
- REST API, beneath the Web application, to get a token, list the formats of a URL,
  start a download, check its status and its progress, list the downloads by status,
  one page at a time, fetch the downloaded files, retain them or not, and delete the downloads
  (see [Development](docs/DEVELOPMENT.md#rest-api))


## Planned Features

- Download the whole history and all the files
- REST API endpoints for all of the above


## Requirements

- Python 3.13 or later
- Docker with `docker compose`, to run the packaged application
- `ffmpeg` and a JavaScript runtime (`deno` or `node`), used by `yt-dlp`:
  the Docker image includes them, see [Development](docs/DEVELOPMENT.md) to run without Docker
- `nginx`, to proxy the application


## Quick Start

```bash
# Build the Docker image and run the application
$ make docker-build
$ make docker-up

# Create a user (the command asks for the password)
$ docker compose -f docker/docker-compose.yml exec yudo yudo-admin add-user alice
```

The application listens on `http://127.0.0.1:8000`, to be proxied by `nginx`:
see [Development](docs/DEVELOPMENT.md) for the settings and for running it without Docker.


## Documentation

- [Changelog](docs/CHANGELOG.md)
- [Development](docs/DEVELOPMENT.md)


## License

`yudo` is released under the terms of the
GNU General Public License v3.0 or later:
see the [LICENSE](LICENSE) file for details.
