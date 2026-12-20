# Development

> [!NOTE]
> The examples in the documentation use `micromamba`
> to manage virtual environments; feel free to replace it
> with your favorite tool (`conda`, `uv`, etc.).

## Setup Development Environment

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


## REST API

The REST API is served beneath the Web application, by the same backend, under `/api/v1`.
In development mode the backend listens on port 8000 (the frontend on port 3000):

```bash
# Exchange the username and the password for a token
$ curl -X POST http://localhost:8000/api/v1/auth \
       -H 'Content-Type: application/json' \
       -d '{"username": "yudo", "password": "yudo"}'
{"access_token":"<token>","expires_in":604800,"token_type":"Bearer"}

# Revoke the token
$ curl -X DELETE http://localhost:8000/api/v1/auth \
       -H 'Authorization: Bearer <token>'
```

| Endpoint              | Request                                                  | Response                                               |
|-----------------------|----------------------------------------------------------|--------------------------------------------------------|
| `POST /api/v1/auth`   | JSON object with the `username` and `password` strings   | `200`, with `access_token`, `expires_in` (seconds), and `token_type`; `400` if the body is malformed; `401` if the credentials are not valid |
| `DELETE /api/v1/auth` | `Authorization: Bearer <token>` header                   | `204`, and the token is no longer valid; `401` if the token is missing, unknown, or expired |

- The other endpoints will require the `Authorization: Bearer <token>` header as well.
- The errors are JSON objects too, e.g. `{"error": "Invalid username or password."}`.
  A `401` for a missing or invalid token has the `WWW-Authenticate: Bearer` header.
- All the responses have the `Cache-Control: no-store` header.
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

The SQLite DB is stored in the Docker volume `yudo_data`, mounted on `/data`.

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
│       ├── pages.py                        # pages and components (login dialog)
│       └── state.py                        # state and event handlers
├── tests/
│   ├── __init__.py
│   ├── conftest.py                         # shared fixtures (temporary DB, test user)
│   ├── test_api.py
│   ├── test_auth.py
│   ├── test_cli.py
│   ├── test_db.py
│   ├── test_package.py                     # package metadata tests
│   ├── test_pages.py
│   └── test_state.py
├── .dockerignore
├── LICENSE
├── MANIFEST.in
├── Makefile
├── README.md
├── pyproject.toml
└── rxconfig.py                             # Reflex configuration
```
