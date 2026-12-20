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
> only the user authentication is implemented so far.


## Features

- User authentication: the application asks for a username and a password,
  and keeps the user signed in for 7 days
- REST API, beneath the Web application: `POST /api/v1/auth` exchanges
  a username and a password for a token, `DELETE /api/v1/auth` revokes it
  (see [Development](docs/DEVELOPMENT.md#rest-api))


## Planned Features

- Download a video from an URL supported by `yt-dlp`,
  choosing the quality and the output file name
- Download the audio only, e.g. in AAC/MP4, MP3, or OGG format
- Download history, with files deleted after about 1 hour
  unless marked as "to be retained"
- Download or delete the retained files
- Download the whole history and all the files
- REST API endpoints for all of the above


## Requirements

- Python 3.13 or later
- Docker with `docker compose`, to run the packaged application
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
