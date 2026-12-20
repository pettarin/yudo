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

# Stop it
$ make docker-down
```

The SQLite DB is stored in the Docker volume `yudo_data`, mounted on `/data`.


## Project Structure

```
yudo/
├── docker/
│   ├── Dockerfile                          # container image of the application
│   └── docker-compose.yml                  # runs the application with docker compose
├── docs/
│   ├── CHANGELOG.md                        # releases and their changes
│   └── DEVELOPMENT.md                      # this file
├── res/
│   └── copyright_header.txt                # header prepended to every source file
├── src/
│   └── yudo/
│       └── __init__.py                     # version
├── tests/
│   ├── __init__.py
│   └── test_package.py                     # package metadata tests
├── LICENSE
├── MANIFEST.in
├── Makefile
├── README.md
└── pyproject.toml
```
