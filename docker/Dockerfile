# Build from the root directory of the project:
#
#   $ docker build -f docker/Dockerfile -t yudo .
#
# or, better, with docker compose (see docker-compose.yml in this directory).

FROM python:3.13-slim

# ffmpeg is needed by yt-dlp to merge video/audio streams and to extract audio
RUN apt-get update \
    && apt-get install --yes --no-install-recommends ffmpeg \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY LICENSE README.md pyproject.toml ./
COPY src ./src

RUN pip install --no-cache-dir .

# the SQLite DB lives in /data, backed by a Docker volume
RUN useradd --create-home yudo \
    && mkdir /data \
    && chown yudo:yudo /data
USER yudo
VOLUME /data

EXPOSE 8000

# TODO replace with the gunicorn command line, once the Web application exists
CMD ["python", "-c", "import yudo; print(yudo.__version__)"]
