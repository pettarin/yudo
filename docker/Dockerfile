# Build with docker compose (see docker-compose.yml in this directory),
# which reads the build arguments from the `.env` file in this directory:
#
#   $ make docker-build
#
# or, from the root directory of the project, with the default build arguments:
#
#   $ docker build -f docker/Dockerfile -t yudo .

# --- stage 1: build the frontend, as static files ---
FROM python:3.13-slim AS frontend

# curl and unzip are needed by Reflex to install bun, which builds the frontend
RUN apt-get update \
    && apt-get install --yes --no-install-recommends ca-certificates curl unzip \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY LICENSE README.md pyproject.toml rxconfig.py ./
COPY reflex.lock ./reflex.lock
COPY src ./src

RUN pip install --no-cache-dir .

# Whether the browser sends the session cookie over HTTPS only.
# It is compiled into the frontend: changing it requires building the image again.
ARG YUDO_COOKIE_SECURE=false
RUN YUDO_COOKIE_SECURE=${YUDO_COOKIE_SECURE} reflex export --frontend-only --no-zip

# --- stage 2: the application ---
FROM python:3.13-slim

# ffmpeg is needed by yt-dlp to merge video/audio streams and to extract audio
RUN apt-get update \
    && apt-get install --yes --no-install-recommends ffmpeg \
    && rm -rf /var/lib/apt/lists/*

# deno is the JavaScript runtime that yt-dlp needs to list all the formats of YouTube
COPY --from=denoland/deno:bin-2.9.9 /deno /usr/local/bin/deno

WORKDIR /app

COPY LICENSE README.md pyproject.toml rxconfig.py ./
COPY src ./src

RUN pip install --no-cache-dir .

# the SQLite DB lives in /data and the downloaded files in /downloads,
# each backed by a Docker volume
RUN useradd --create-home yudo \
    && mkdir /data /downloads \
    && chown yudo:yudo /data /downloads

# Reflex writes into .web/backend when it starts, the rest is read-only
COPY --from=frontend --chown=yudo:yudo /app/.web/backend ./.web/backend
COPY --from=frontend /app/.web/build/client ./.web/build/client
COPY --from=frontend /app/.web/routes.json ./.web/routes.json

USER yudo
VOLUME /data /downloads

# The variables starting with "__" are internal to Reflex (checked with 0.12.1):
# `reflex run --env prod --single-port` sets them to make the backend
# serve the frontend built in stage 1, without compiling it again.
ENV REFLEX_ENV_MODE=prod \
    REFLEX_STATES_WORKDIR=/tmp/yudo-states \
    YUDO_DB_PATH=/data/yudo.sqlite3 \
    YUDO_DOWNLOADS_DIR=/downloads \
    __REFLEX_MOUNT_FRONTEND_COMPILED_APP=true \
    __REFLEX_SKIP_COMPILE=true

EXPOSE 8000

# One worker only: the state of the connected clients lives in the worker.
CMD ["gunicorn", \
     "--worker-class", "asgi", \
     "--workers", "1", \
     "--bind", "0.0.0.0:8000", \
     "reflex.utils.exec:_backend_app()"]
