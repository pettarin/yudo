.PHONY: \
	help \
	build \
	build-all \
	build-sdist \
	build-wheel \
	check-lint \
	check-type-hints \
	clean \
	coverage \
	coverage-html \
	dev-user \
	dist \
	docker-build \
	docker-down \
	docker-up \
	install-e-this \
	install-e-this-dev \
	lint \
	micromamba-create \
	micromamba-create-dev \
	micromamba-install-e-this \
	micromamba-install-e-this-dev \
	micromamba-reinstall-e-this \
	micromamba-reinstall-e-this-dev \
	micromamba-reinstall-e-this-dev-test \
	micromamba-remove \
	micromamba-remove-dev \
	reinstall-e-this \
	reinstall-e-this-dev \
	reinstall-e-this-dev-test \
	run \
	test \
	test-all \
	test-unit \
	uninstall-this \
	upload-production-pypi \
	upload-test-pypi

DOCKER_COMPOSE = docker compose

help:
	@echo "Available targets:"
	@echo "  build                      - Synonym of build-all"
	@echo "  build-all                  - Build all distribution packages"
	@echo "  build-sdist                - Build source distribution (sdist) tarball"
	@echo "  build-wheel                - Build wheel distribution"
	@echo "  check-lint                 - Run linter (check only)"
	@echo "  check-type-hints           - Run mypy type checker"
	@echo "  clean                      - Remove build artifacts and cache files"
	@echo "  coverage                   - Run tests with coverage report (all formats)"
	@echo "  coverage-html              - Run tests with coverage report in HTML format"
	@echo "  dev-user                   - Create the test user (yudo / yudo) in the local DB"
	@echo "  dist                       - Create distribution packages (same as build)"
	@echo "  docker-build               - Build the Docker image"
	@echo "  docker-down                - Stop the application run with docker compose"
	@echo "  docker-up                  - Run the application with docker compose"
	@echo "  install-e-this             - Install package in editable mode"
	@echo "  install-e-this-dev         - Install package in editable mode with dev dependencies"
	@echo "  lint                       - Format the code"
	@echo "  reinstall-e-this           - Install package in editable mode"
	@echo "  reinstall-e-this-dev       - Install package in editable mode with dev dependencies"
	@echo "  reinstall-e-this-dev-test  - Install package in editable mode with dev dependencies and run all tests"
	@echo "  run                        - Run the application in development mode"
	@echo "  test                       - Synonym of test-all"
	@echo "  test-all                   - Run all checks (tests, linter, and type checker)"
	@echo "  test-unit                  - Run tests"
	@echo "  uninstall-this             - Uninstall the package"

install-e-this:
	pip install -e .

install-e-this-dev:
	pip install -e .[dev]

uninstall-this:
	pip uninstall yudo --yes

reinstall-e-this: \
	uninstall-this \
	install-e-this

reinstall-e-this-dev: \
	uninstall-this \
	install-e-this-dev

reinstall-e-this-dev-test: \
	reinstall-e-this-dev \
	test

test: \
	test-all

test-all: \
	test-unit \
	check-lint \
	check-type-hints

test-unit:
	pytest

coverage: \
	coverage-html

coverage-html:
	pytest --cov-report=html

check-lint:
	ruff check src/ tests/

check-type-hints:
	mypy src/

clean:
	rm -rf build/
	rm -rf dist/
	rm -rf *.egg-info
	rm -rf src/*.egg-info
	rm -rf .pytest_cache/
	rm -rf .mypy_cache/
	rm -rf .ruff_cache/
	rm -rf htmlcov/
	rm -rf .coverage
	find . -type d -name __pycache__ -exec rm -rf {} +
	find . -type f -name '*.pyc' -delete

build: \
	build-all

build-all: \
	clean \
	build-sdist \
	build-wheel

build-sdist: \
	clean
	python -m build --sdist

build-wheel: \
	clean
	python -m build --wheel

dist: \
	build

lint:
	ruff format src/ tests/

# run the application locally
dev-user:
	yudo-admin add-user yudo --password yudo

run:
	reflex run

# docker specific
docker-build:
	$(DOCKER_COMPOSE) -f docker/docker-compose.yml build

docker-down:
	$(DOCKER_COMPOSE) -f docker/docker-compose.yml down

docker-up:
	$(DOCKER_COMPOSE) -f docker/docker-compose.yml up --detach

# micromamba env specific
micromamba-create:
	micromamba create -n yudo_env python==3.13 --yes

micromamba-install-e-this:
	micromamba run -n yudo_env make install-e-this

micromamba-remove:
	micromamba env remove -n yudo_env --yes

micromamba-reinstall-e-this: \
	micromamba-remove\
	micromamba-create\
	micromamba-install-e-this

micromamba-create-dev:
	micromamba create -n yudo_dev python==3.13 --yes

micromamba-install-e-this-dev:
	micromamba run -n yudo_dev make install-e-this-dev

micromamba-remove-dev:
	micromamba env remove -n yudo_dev --yes

micromamba-reinstall-e-this-dev: \
	micromamba-remove-dev \
	micromamba-create-dev \
	micromamba-install-e-this-dev

micromamba-reinstall-e-this-dev-test: \
	micromamba-reinstall-e-this-dev \
	test

upload-production-pypi: \
	reinstall-e-this-dev-test \
	clean \
	build-all
	python3 -m twine upload --repository pypi dist/*

upload-test-pypi: \
	reinstall-e-this-dev-test \
	clean \
	build-all
	python3 -m twine upload --repository testpypi dist/*

