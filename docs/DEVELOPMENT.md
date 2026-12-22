# Development

> [!NOTE]
> The examples in the documentation use `micromamba`
> to manage virtual environments; feel free to replace it
> with your favorite tool (`conda`, `uv`, etc.).

## Setup Development Environment

`yt-dlp` needs two programs, to be found in the `PATH`:

- `ffmpeg`, to add the audio track to the video formats that have none, to store a video
  in the container of a quick download, and to extract and convert the audio;
- a JavaScript runtime, `deno` or `node`, to list all the formats of YouTube:
  without it, `yt-dlp` logs a warning and some formats may be missing.

Install from source in a virtual environment, with development extras:

```bash
$ cd yudo

$ micromamba create -n yudo_dev python=3.13
$ micromamba activate yudo_dev

(yudo_dev) $ pip install -e ".[dev]"
(yudo_dev) $ # or
(yudo_dev) $ make install-e-this-dev
```

> [!NOTE]
> The `dev` option installs the regular PyPI package `yudo`,
> plus additional tools (e.g., `coverage`, `mypy`, `ruff`, etc.)
> needed for development activities.


## Running the Application

Run the commands from the root directory of the project, which contains `rxconfig.py`:

```bash
# Create the test user: username "yudo", password "yudo"
(yudo_dev) $ make dev-user

# Run the application in development mode, with hot reload
(yudo_dev) $ make run
# OR equivalently
(yudo_dev) $ reflex run
```

Then open `http://localhost:3000`: the login dialog is the default view.
After signing in, enter the URL of a video, and optionally the name of the output file
and whether to retain it. "Download" (or the Enter key) starts a quick download in background,
with the "Type", "Codec", "Format", and "Quality" options below the URL.
"Analyze" lists instead the available formats, in a "Video" panel and an "Audio" panel:
choose one format, and "Download selected format" starts its download in background.
Either way, the confirmation of the download replaces the formats, and the URL is cleared:
the confirmation is not shown anymore after going to another page and back.
"History", in the header, lists the downloads in a table, with their status and their progress:
the title of a completed download saves its file, and the icons of each row save the file,
open the original URL, show the details of the download, and delete it.
The checkboxes select several downloads, as "Select Failed" and "Select Completed" do
by status: "Download Selected" saves their files, and "Delete Selected" deletes them at once.

> [!NOTE]
> The first run downloads the frontend tools and packages into the `.web/` directory:
> it needs `curl` and `unzip`, or a recent Node.js.
> The versions of the frontend packages are locked in the `reflex.lock/` directory,
> which is under version control.

To create other users, use `yudo-admin`, which asks for the password:

```bash
(yudo_dev) $ yudo-admin add-user alice
```

The application reads the following environment variables:

| Variable             | Default          | Meaning                                                    |
|----------------------|------------------|------------------------------------------------------------|
| `YUDO_COOKIE_SECURE` | `false`          | If `true`, the session cookie is sent over HTTPS only (\*) |
| `YUDO_DB_PATH`       | `./yudo.sqlite3` | Path of the SQLite DB file, created if missing             |
| `YUDO_DOWNLOADS_DIR` | `./downloads`    | Directory of the downloaded files, created if missing      |

(\*) The value is compiled into the frontend: it is read when the frontend is built,
not when the application starts.

The settings of Reflex can be changed in `rxconfig.py`,
or with environment variables like `REFLEX_SECRET_KEY`:
see the [Reflex documentation](https://reflex.dev/docs/advanced-onboarding/configuration).


## Authentication

- Users are stored in the `users` table of the SQLite DB,
  with their passwords hashed with scrypt and a random salt.
- A successful login creates a random token: the browser keeps it
  in the `yudo_session` cookie for 7 days, the `sessions` table stores its SHA-256 hash.
- Every time the page is loaded, the cookie is checked against the `sessions` table.
- A token of the REST API is a login session too: it is stored in the same table,
  it lasts 7 days as well, and it is accepted as the `yudo_session` cookie (and vice versa).
- No user is created automatically, the test user included.
- The endpoint of the REST API that serves the file of a download accepts the
  `yudo_session` cookie in place of the token, because a browser cannot add the token
  to the request of a file to save. No other endpoint does: the cookie is sent
  by the browser without the user asking for it, and it is `SameSite=Strict`.
- Every action for a user (analysis, download, history) checks the session again,
  so that an expired or deleted session cannot be used from a page left open.


## Downloads

- A quick download does not analyze the URL first: its options are preferences,
  and what the site does not offer is replaced by the closest thing that it offers.
  If the URL cannot be downloaded at all, the download fails, as the history tells.
  - Type: `video` or `audio` (audio only).
  - Codec, for a video: `auto`, `h264`, `h265`, `vp9`, or `av1`. The preferred codec
    wins over the quality: e.g. H.264 at 1080p is preferred to VP9 at 2160p.
    An audio has no codec to prefer: `auto` only.
  - Format, for a video: `auto`, `mp4`, `webm`, or `mkv`. The video is never converted:
    its streams are stored in the container. Any stream fits `mp4` and `mkv`;
    only the streams that the site offers in WebM fit `webm`,
    otherwise the video keeps the container of the site.
  - Format, for an audio: `auto`, `m4a` (AAC), `mp3`, or `ogg` (Vorbis). With `auto`
    the audio is never converted. With the other formats, `ffmpeg` converts the best audio
    of the site, unless the site offers the audio in that format already.
  - Quality, for a video: `best`, or the maximum height: `2160p`, `1440p`, `1080p`, `720p`,
    `480p`, `360p`, or `240p`. If the site has nothing that small, the smallest is downloaded.
  - Quality, for an audio: `best`, or the bitrate: `192k`, `128k`, or `96k`. It is the maximum
    bitrate of an audio that is not converted, and the bitrate of a converted one.
- "Analyze" asks `yt-dlp` for the formats of the URL, once, without downloading anything,
  and lists both the video formats and the audio-only formats: a URL can have formats
  of one kind only, and the analysis fails if it has none.
  The video formats are sorted by resolution, frame rate, and bitrate;
  the audio-only formats by bitrate and sample rate; always from the best to the worst.
  Each format is described in two rows: its identifier, in brackets, with the resolution
  and the frame rate of a video, or the bitrate and the sample rate of an audio;
  then the extension, the codec, the bitrate of a video, the size, and the note of the site.
- A video format without audio track is downloaded together with the best audio track,
  and `ffmpeg` merges them: if the two do not fit in the container of the video,
  the result is a Matroska file (`.mkv`).
- A download is a row of the `downloads` table, and runs in a thread of the backend:
  it does not need the browser to stay open. At most 2 downloads run at the same time.
- The status of a download is `queued`, `downloading`, `completed`, or `failed`
  (with the error of `yt-dlp`).
- While a download runs, `yt-dlp` reports its progress, which is recorded at most once
  per second: the percentage, the speed, and the estimated time left. The progress is the one
  of the file that is being downloaded: a video and its audio track are two files,
  downloaded one after the other, so the percentage goes from 0 to 100 twice;
  then it stays at 100 while `ffmpeg` merges or converts them.
- The files of the download with identifier `N` are in the `N/` subdirectory
  of the downloads directory. The file is named after the title of the video,
  or as the user asked: the extension is always added.
- Unless the download is marked as "to be retained", its file is deleted 1 hour
  after the download completed, and its status becomes `expired`:
  a task of the backend looks for the expired files every minute.
- Whether a download is retained can be changed later, while the download is queued or running,
  and for as long as it has its file: not once it failed, or its file was deleted.
  A file that is not retained anymore is deleted 1 hour after the change.
- A download interrupted by a restart of the application is marked as `failed`
  when the application starts again.
- Deleting a download removes its row and its files, whatever its status. A queued download
  does not start; a running one stops the next time it reports its progress,
  that is, within a few seconds.
- Only single videos with `http://` or `https://` URLs are accepted:
  no playlists, no live streams.
- The "History" page (`/history`) lists the downloads of the user in a table,
  the most recent first (by identifier), 20 per page, whatever their status:
  the running ones show a progress bar, the speed, and the time left.
  The first column is the identifier of the download; the title of the video is cut
  after 80 characters; the codec, the format, and the quality share a column, which shows
  the ones that the download has. The times are shown in the time zone of the browser.
- The checkbox of the "Retain" column tells whether the file of the download is retained,
  and changes it: it is disabled for the downloads that have no file anymore.
- The title of a completed download, and the first icon of its row, save its file,
  until the file is deleted: the backend checks the session and the download,
  then the browser asks the REST API for the file, authenticated by the session cookie.
- The other icons of a row open the original URL in another tab of the browser,
  open the page of the download, and delete the download, after a confirmation.
- The checkbox of a row selects its download, and the checkbox in the header of the table
  selects or clears all the downloads of the page. Above the table, "Select Failed"
  and "Select Completed" select the downloads of the page that have that status,
  and only them: what was selected before is cleared. "Download Selected"
  saves the files of the selected downloads that are completed, each one through a hidden
  frame of its own (the browser can ask the user to allow the site to save several files),
  and keeps the selection;
  "Delete Selected" deletes the selected downloads at once, without a confirmation.
  Only downloads of the page shown can be selected: changing page clears the selection.
- The page of a download (`/downloads/N`) shows its details: the original URL, the type,
  the codec, the format, the quality, the name and the size of the file, when the download
  was queued, started, and completed, and until when the file is kept.
  It has the buttons that save the file and delete the download.
- While the "History" page or the page of a download is open, it reloads what it shows
  every 2 seconds. The browser keeps the timer and asks the backend: the refreshes stop
  when the page is closed or left, or when the user signs out.


## REST API

The REST API is served beneath the Web application, by the same backend, under `/api/v1`.
In development mode the backend listens on port 8000 (the frontend on port 3000):

```bash
# Exchange the username and the password for a token
$ curl -X POST http://localhost:8000/api/v1/auth \
       -H 'Content-Type: application/json' \
       -d '{"username": "yudo", "password": "yudo"}'
{"access_token":"<token>","expires_in":604800,"token_type":"Bearer"}

# List the video formats and the audio-only formats of a URL, the best first
$ curl -X POST http://localhost:8000/api/v1/formats \
       -H 'Authorization: Bearer <token>' \
       -d '{"url": "https://www.youtube.com/watch?v=..."}'
{"audio_formats":[{"id":"140","label":"130 kbps · 44.1 kHz · m4a · ...",...},...],
 "duration_seconds":19,"title":"...","url":"https://www.youtube.com/watch?v=...",
 "video_formats":[{"id":"18","label":"320x240 · 15 fps · mp4 · ...",...},...]}

# Start the download of a format, in background: "kind" is "video" for a format
# of "video_formats", and "audio" for one of "audio_formats"
$ curl -X POST http://localhost:8000/api/v1/downloads \
       -H 'Authorization: Bearer <token>' \
       -d '{"url": "https://www.youtube.com/watch?v=...", "kind": "video", "format_id": "18"}'
{"id":1,"status":"queued",...}

# Or start a quick download, without listing the formats first: here the audio, as MP3.
# The "codec", "format", and "quality" options are optional (see "Downloads" above)
$ curl -X POST http://localhost:8000/api/v1/downloads \
       -H 'Authorization: Bearer <token>' \
       -d '{"url": "https://www.youtube.com/watch?v=...", "kind": "audio", "format": "mp3",
            "quality": "128k"}'
{"id":2,"status":"queued",...}

# Check the status of the download, until it is "completed" or "failed"
$ curl http://localhost:8000/api/v1/downloads/1 -H 'Authorization: Bearer <token>'

# List the downloads, the most recent first: here the second page of 20 of the ones that ended
$ curl 'http://localhost:8000/api/v1/downloads?status=completed,failed&limit=20&offset=20' \
       -H 'Authorization: Bearer <token>'
{"downloads":[{"id":1,"status":"completed",...},...],"limit":20,"offset":20,"total":21}

# Save the file of a completed download, with the name that the server gives it
$ curl -OJ http://localhost:8000/api/v1/downloads/1/file -H 'Authorization: Bearer <token>'

# Retain the file of a download, instead of deleting it after 1 hour (or the opposite)
$ curl -X PATCH http://localhost:8000/api/v1/downloads/1 \
       -H 'Authorization: Bearer <token>' -H 'Content-Type: application/json' \
       -d '{"retain": true}'
{"id":1,"retain":true,"expires_at":null,...}

# Delete a download and its file: if the download is running, it stops
$ curl -X DELETE http://localhost:8000/api/v1/downloads/1 -H 'Authorization: Bearer <token>'

# Revoke the token
$ curl -X DELETE http://localhost:8000/api/v1/auth \
       -H 'Authorization: Bearer <token>'
```

| Endpoint              | Request                                                  | Response                                               |
|-----------------------|----------------------------------------------------------|--------------------------------------------------------|
| `POST /api/v1/auth`   | JSON object with the `username` and `password` strings   | `200`, with `access_token`, `expires_in` (seconds), and `token_type`; `400` if the body is malformed; `401` if the credentials are not valid |
| `DELETE /api/v1/auth` | `Authorization: Bearer <token>` header                   | `204`, and the token is no longer valid; `401` if the token is missing, unknown, or expired |
| `POST /api/v1/formats` | JSON object with the `url` string | `200`, with `title`, `duration_seconds`, `url`, and the `video_formats` and the `audio_formats`, the best first, either of which can be empty; `400` if the body is malformed; `422` if the URL cannot be analyzed |
| `POST /api/v1/downloads` | JSON object with the `url` and `kind` (`video` or `audio`) strings; either the `format_id` string, to download a listed format, or the optional `codec` (default: `auto`), `format` (default: `auto`), and `quality` (default: `best`) strings, for a quick download; and optionally the `file_name` string and the `retain` boolean (default: `false`) | `202`, with the queued download, and its URL in the `Location` header; `400` if the body is malformed |
| `GET /api/v1/downloads` | Optional query parameters: `status` (one or more statuses, repeated or separated by commas), `limit` (at least 1; default: no limit), and `offset` (default: 0) | `200`, with the `downloads` of the user in the statuses, the most recent first, their `total` number, and the `limit` (`null` if none) and the `offset` of the request; `400` if a query parameter is not valid |
| `GET /api/v1/downloads/{id}` | | `200`, with the download; `404` if it does not exist or it is the one of another user |
| `PATCH /api/v1/downloads/{id}` | JSON object with the `retain` boolean only | `200`, with the download after the change: the file of a `completed` download that is not retained anymore expires 1 hour after the change; `400` if the body is malformed; `404` if the download does not exist or it is the one of another user; `409` if the download is `failed` or `expired` |
| `DELETE /api/v1/downloads/{id}` | | `204`, and the download and its file are deleted, whatever the status of the download: a running download stops; `404` if the download does not exist or it is the one of another user |
| `GET /api/v1/downloads/{id}/file` | Optional `Range` header, to get a part of the file | `200` with the file, as an attachment with its name, or `206` with the part; `404` if the download does not exist or it is the one of another user; `409` if the download is not `completed`; `410` if the file was deleted |

- All the endpoints but `POST /api/v1/auth` require the `Authorization: Bearer <token>` header,
  and answer `401` without a valid token. Only `GET /api/v1/downloads/{id}/file` accepts,
  without that header, the session cookie of the Web application
  (see [Authentication](#authentication)).
- A format has the `id` to ask for its download, a `label` describing it (also split
  in the two rows that the Web application shows: `summary` and `details`), and the single values:
  `ext`, `resolution`, `fps`, `video_codec`, `audio_codec`, `bitrate_kbps`, `sample_rate_hz`,
  `size_bytes`, `has_audio`, and `note`. The unknown values are `null` or empty.
- A download has `id`, `url`, `kind`, `format_id`, `codec`, `format`, `quality`, `title`,
  `file_name`, `retain`, `status`, `error`, and the `created_at`, `started_at`, `completed_at`,
  and `expires_at` times, in seconds since the epoch (see [Downloads](#downloads)).
  It also has `file_size`, in bytes, once it completed; `progress_percent` (from 0 to 100),
  once it started; and `speed_bytes_per_second` and `eta_seconds`, while it runs.
  What is unknown, or does not apply, is `null`.
  A quick download has an empty `format_id`, and an empty `title` until it completes;
  the other downloads have empty `codec`, `format`, and `quality`.
  The file of a `completed` download is served by `GET /api/v1/downloads/{id}/file`.
- The errors are JSON objects too, e.g. `{"error": "Invalid username or password."}`.
  A `401` for a missing or invalid token has the `WWW-Authenticate: Bearer` header.
- All the responses have the `Cache-Control: no-store` header, the files included.
- New endpoints go in `src/yudo/api.py`: the ones that need an authenticated user
  call `require_user(request)` first, which returns the username or raises the `401` error.


## Running Tests

```bash
# Run all checks (unit tests, linter, and type checker)
(yudo_dev) $ make test-all
# OR equivalently
(yudo_dev) $ make test

# Run unit tests only
(yudo_dev) $ make test-unit

# Run unit tests with coverage (HTML report produced in the `htmlcov/` directory)
(yudo_dev) $ make coverage

# Format the code
(yudo_dev) $ make lint

# Run linter
(yudo_dev) $ make check-lint

# Run type checker
(yudo_dev) $ make check-type-hints
```


## Docker

```bash
# Build the Docker image
$ make docker-build

# Run the application with docker compose
$ make docker-up

# Create a user (the command asks for the password)
$ docker compose -f docker/docker-compose.yml exec yudo yudo-admin add-user alice

# Stop it
$ make docker-down
```

The image builds the frontend as static files, and serves them and the backend
on port 8000 with `gunicorn` and its `asgi` worker.
The container port is published on `127.0.0.1:8000` only.

The SQLite DB is stored in the Docker volume `yudo_data`, mounted on `/data`,
and the downloaded files in the Docker volume `yudo_downloads`, mounted on `/downloads`.
The image includes `ffmpeg` and `deno`, which `yt-dlp` needs.

The following variables can be set in the environment, or in the `docker/.env` file
(not under version control):

| Variable                    | Default | Meaning                                                           |
|-----------------------------|---------|-------------------------------------------------------------------|
| `REFLEX_SECRET_KEY`         | (empty) | Key signing the browser sessions of Reflex, at least 32 bytes (\*) |
| `REFLEX_TRUSTED_PROXY_HOPS` | `1`     | Number of proxies whose `X-Forwarded-*` headers are trusted       |
| `YUDO_COOKIE_SECURE`        | `false` | If `true`, the session cookie is sent over HTTPS only (\*\*)       |

(\*) If empty, a temporary key is generated at every start.
Create one with `python -c "import secrets; print(secrets.token_hex(32))"`.

(\*\*) Set it to `true` when `nginx` serves the application over HTTPS.
It is a build argument: run `make docker-build` again after changing it.


## nginx

The application uses a WebSocket, so `nginx` must forward the upgrade headers:

```nginx
map $http_upgrade $connection_upgrade {
    default upgrade;
    ''      close;
}

server {
    listen 443 ssl;
    server_name yudo.example.com;
    # ssl_certificate, ssl_certificate_key, ...

    location / {
        proxy_pass http://127.0.0.1:8000;
        proxy_http_version 1.1;
        proxy_set_header Host $host;
        proxy_set_header Upgrade $http_upgrade;
        proxy_set_header Connection $connection_upgrade;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_read_timeout 1h;
    }
}
```

The application does not limit the rate of the login attempts.
For the REST API, `nginx` can do it, e.g. allowing 10 attempts per minute for each address:

```nginx
# in the http block
limit_req_zone $binary_remote_addr zone=yudo_auth:1m rate=10r/m;

# in the server block
location = /api/v1/auth {
    limit_req zone=yudo_auth burst=5 nodelay;
    limit_req_status 429;
    proxy_pass http://127.0.0.1:8000;
    proxy_set_header Host $host;
    proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
    proxy_set_header X-Forwarded-Proto $scheme;
}
```

> [!NOTE]
> Over HTTPS, the frontend connects to the backend on the default port 443:
> to serve the application on another HTTPS port, set `REFLEX_API_URL`
> to its public URL when building the frontend.


## Project Structure

```
yudo/
├── docker/
│   ├── Dockerfile                          # container image of the application
│   └── docker-compose.yml                  # runs the application with docker compose
├── docs/
│   ├── CHANGELOG.md                        # releases and their changes
│   └── DEVELOPMENT.md                      # this file
├── reflex.lock/                            # locked versions of the frontend packages
├── res/
│   ├── copyright_header.txt                # header prepended to every source file
│   └── short_description.txt               # one-line description of the project
├── src/
│   └── yudo/
│       ├── __init__.py                     # version
│       ├── api.py                          # the REST API, served under /api/v1
│       ├── app.py                          # the Reflex application and its routes
│       ├── auth.py                         # users, passwords, and login sessions
│       ├── cli.py                          # the yudo-admin command line tool
│       ├── db.py                           # access to the SQLite DB
│       ├── downloads.py                    # downloads: records, execution, deletion
│       ├── pages.py                        # pages and components (login dialog, forms, history, download)
│       ├── state.py                        # state and event handlers
│       └── ytdlp.py                        # formats and downloads, with yt-dlp
├── tests/
│   ├── __init__.py
│   ├── conftest.py                         # shared fixtures (temporary DB, fake yt-dlp)
│   ├── test_api.py
│   ├── test_auth.py
│   ├── test_cli.py
│   ├── test_db.py
│   ├── test_downloads.py
│   ├── test_package.py                     # package metadata tests
│   ├── test_pages.py
│   ├── test_state.py
│   └── test_ytdlp.py
├── .dockerignore
├── LICENSE
├── MANIFEST.in
├── Makefile
├── README.md
├── pyproject.toml
└── rxconfig.py                             # Reflex configuration
```
